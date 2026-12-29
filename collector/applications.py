"""FARO commercial app catalog and versioned, source-backed monthly plan facts.

Separate apps, model variants, billing products and plan snapshots. A documented
model label links identities, not benchmark settings or plan entitlements.
No price scraping or API calls are performed by this importer.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
TASKS = {"text_to_image", "image_edit", "text_to_video", "image_to_video", "video_edit"}
APP_STATUSES = {"listed", "needs_verification", "retired"}
KINDS = {"direct", "multi_model", "pay_as_you_go"}
UNITS = {"credits", "priority_credits", "compute_units", "fast_tokens", "gpu_minutes", "unspecified"}
PERIODS = {"month", "day", "one_time", "unspecified"}
MATCHES = {"documented_name", "candidate", "not_in_catalog"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS commercial_billing_groups (
  billing_group TEXT PRIMARY KEY, pricing_url TEXT
);
CREATE TABLE IF NOT EXISTS commercial_apps (
  app_id TEXT PRIMARY KEY, name TEXT NOT NULL, billing_group TEXT NOT NULL
    REFERENCES commercial_billing_groups(billing_group),
  website TEXT NOT NULL, evidence_url TEXT NOT NULL, kind TEXT NOT NULL,
  status TEXT NOT NULL, observed_on TEXT NOT NULL, note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS commercial_app_tasks (
  app_id TEXT NOT NULL REFERENCES commercial_apps(app_id), task TEXT NOT NULL,
  PRIMARY KEY(app_id,task)
);
CREATE TABLE IF NOT EXISTS commercial_app_offers (
  app_id TEXT NOT NULL REFERENCES commercial_apps(app_id), offered_label TEXT NOT NULL,
  provider TEXT NOT NULL, model_id TEXT REFERENCES catalog_models(model_id),
  candidate_model_id TEXT REFERENCES catalog_models(model_id),
  match_status TEXT NOT NULL, evidence_url TEXT NOT NULL, observed_on TEXT NOT NULL,
  note TEXT NOT NULL,
  PRIMARY KEY(app_id,offered_label),
  CHECK((match_status='documented_name' AND model_id IS NOT NULL AND candidate_model_id IS NULL)
     OR (match_status='candidate' AND model_id IS NULL AND candidate_model_id IS NOT NULL)
     OR (match_status='not_in_catalog' AND model_id IS NULL AND candidate_model_id IS NULL))
);
CREATE TABLE IF NOT EXISTS commercial_price_runs (
  run_id TEXT PRIMARY KEY, observed_on TEXT NOT NULL, imported_at TEXT NOT NULL,
  market TEXT NOT NULL, method TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS commercial_price_groups (
  run_id TEXT NOT NULL REFERENCES commercial_price_runs(run_id),
  billing_group TEXT NOT NULL REFERENCES commercial_billing_groups(billing_group),
  coverage TEXT NOT NULL, PRIMARY KEY(run_id,billing_group)
);
CREATE TABLE IF NOT EXISTS commercial_monthly_plans (
  run_id TEXT NOT NULL, billing_group TEXT NOT NULL, plan_name TEXT NOT NULL,
  price_minor INTEGER NOT NULL CHECK(price_minor>=0), currency TEXT NOT NULL,
  price_kind TEXT NOT NULL, allowance_quantity DOUBLE PRECISION,
  allowance_unit TEXT NOT NULL, allowance_period TEXT NOT NULL,
  tax TEXT NOT NULL, evidence_url TEXT NOT NULL, note TEXT NOT NULL,
  PRIMARY KEY(run_id,billing_group,plan_name),
  FOREIGN KEY(run_id,billing_group) REFERENCES commercial_price_groups(run_id,billing_group),
  CHECK(allowance_quantity IS NULL OR allowance_quantity>=0)
);
CREATE TABLE IF NOT EXISTS commercial_api_pricing_sources (
  name TEXT PRIMARY KEY, pricing_url TEXT NOT NULL, note TEXT NOT NULL,
  observed_on TEXT NOT NULL
);
"""
VIEWS = {
    "commercial_current_plans": """
      SELECT p.*,r.observed_on,r.market,r.method,g.coverage
      FROM commercial_monthly_plans p JOIN commercial_price_runs r ON r.run_id=p.run_id
      JOIN commercial_price_groups g ON g.run_id=p.run_id AND g.billing_group=p.billing_group
      JOIN (
        SELECT billing_group,run_id,ROW_NUMBER() OVER (
          PARTITION BY billing_group,market ORDER BY observed_on DESC,imported_at DESC,run_id DESC
        ) AS rn
        FROM commercial_price_groups JOIN commercial_price_runs USING(run_id)
      ) latest ON latest.billing_group=p.billing_group AND latest.run_id=p.run_id AND latest.rn=1
    """,
}


def initialize(db):
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)
    for name, query in VIEWS.items():
        prefix = "CREATE OR REPLACE VIEW" if db.pg else "CREATE VIEW IF NOT EXISTS"
        db.execute(f"{prefix} {name} AS {query}")


def string(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {label}")
    return value


def url(value, optional=False):
    if value is None and optional:
        return
    string(value, "source URL")
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid source URL")


def validate(seed):
    observed = date.fromisoformat(seed["as_of"])
    if observed > datetime.now(timezone.utc).date():
        raise ValueError("Future observation date")
    string(seed["market"], "market")
    string(seed["method"], "method")
    apps, groups = {}, {}
    if not seed["apps"]:
        raise ValueError("Empty catalog")
    for a in seed["apps"]:
        key = string(a["id"], "app id")
        group = string(a["billing_group"], "billing group")
        if not re.fullmatch(r"[a-z0-9-]+", key) or key in apps:
            raise ValueError("Invalid/duplicate app ID")
        string(a["name"], "app name")
        if a["status"] not in APP_STATUSES or a["kind"] not in KINDS:
            raise ValueError("Invalid app status/kind")
        if not isinstance(a["tasks"], list) or set(a["tasks"]) - TASKS or len(set(a["tasks"])) != len(a["tasks"]):
            raise ValueError("Invalid app capabilities")
        for field in ("website", "evidence_url"):
            url(a[field])
        url(a["pricing_url"], optional=True)
        if group in groups and groups[group] != a["pricing_url"]:
            raise ValueError("Shared subscription has conflicting pricing sources")
        groups[group] = a["pricing_url"]
        apps[key] = a
    seen = set()
    for o in seed["offers"]:
        key = (o["app_id"], string(o["offered_label"], "offer label"))
        if key in seen or key[0] not in apps or o["match"] not in MATCHES:
            raise ValueError("Invalid offer")
        if apps[key[0]]["status"] == "retired":
            raise ValueError("Retired app cannot advertise a live offer")
        if (o["match"] == "not_in_catalog") != (o["target"] is None):
            raise ValueError("Invalid matching target")
        string(o["provider"], "model provider")
        url(o["evidence_url"])
        seen.add(key)
    seen.clear()
    for p in seed["plans"]:
        key = (p["billing_group"], string(p["plan_name"], "plan name"))
        if key in seen or key[0] not in groups or not groups[key[0]]:
            raise ValueError("Invalid/duplicate plan")
        if not any(a["billing_group"] == key[0] and a["status"] == "listed"
                   and a["kind"] != "pay_as_you_go" for a in apps.values()):
            raise ValueError("Plan belongs to unavailable or non-subscription service")
        price, qty = p["price_minor"], p["allowance_quantity"]
        if isinstance(price, bool) or not isinstance(price, int) or price < 0:
            raise ValueError("Invalid monthly amount in minor units")
        if not re.fullmatch(r"[A-Z]{3}", p["currency"]) or p["price_kind"] not in {"exact", "from"}:
            raise ValueError("Invalid price semantics")
        if qty is not None and (isinstance(qty, bool) or not isinstance(qty, (int,float))
                                or not math.isfinite(qty) or qty < 0):
            raise ValueError("Invalid allowance")
        if p["allowance_unit"] not in UNITS or p["allowance_period"] not in PERIODS:
            raise ValueError("Invalid allowance unit or period")
        if qty is not None and (p["allowance_unit"] == "unspecified" or p["allowance_period"] == "unspecified"):
            raise ValueError("Quantified allowance requires explicit unit and period")
        if p["tax"] not in {"unknown","included","excluded"}:
            raise ValueError("Invalid VAT status")
        url(p["evidence_url"])
        seen.add(key)
    seen.clear()
    for api in seed["api_pricing_sources"]:
        name=string(api["name"], "API provider")
        if name in seen:
            raise ValueError("Duplicate API pricing source")
        url(api["pricing_url"])
        seen.add(name)
    return apps, groups


def ingest(db, seed):
    apps, groups = validate(seed)
    date_ = seed["as_of"]
    # Resolve precise targets before mutating any data. No fuzzy matching.
    resolved = {}
    for o in seed["offers"]:
        if o["target"] is not None:
            row = db.execute("SELECT model_id FROM catalog_models WHERE provider_id=? AND model_name=?",
                             (o["provider"],o["target"])).fetchone()
            if row is None:
                raise ValueError(f"Unknown catalog target: {o['target']}")
            resolved[o["app_id"],o["offered_label"]] = row[0]
    run_id = hashlib.sha256(json.dumps(seed,sort_keys=True,ensure_ascii=False,
                                      separators=(",",":"),allow_nan=False).encode()).hexdigest()
    if db.execute("SELECT 1 FROM commercial_price_runs WHERE run_id=?", (run_id,)).fetchone():
        return run_id
    timestamp = datetime.now(timezone.utc).isoformat()
    # Do not silently downgrade app/offer inventory with an older source snapshot.
    for a in apps.values():
        old = db.execute("SELECT observed_on FROM commercial_apps WHERE app_id=?", (a["id"],)).fetchone()
        if old and old[0] > date_:
            raise ValueError("Older app snapshot")
    for group, pricing in groups.items():
        db.execute("""INSERT INTO commercial_billing_groups VALUES (?,?)
                      ON CONFLICT(billing_group) DO UPDATE SET pricing_url=excluded.pricing_url""",
                   (group,pricing))
    for a in apps.values():
        db.execute("""INSERT INTO commercial_apps VALUES (?,?,?,?,?,?,?,?,?)
                      ON CONFLICT(app_id) DO UPDATE SET name=excluded.name,billing_group=excluded.billing_group,
                      website=excluded.website,evidence_url=excluded.evidence_url,kind=excluded.kind,
                      status=excluded.status,observed_on=excluded.observed_on,note=excluded.note""",
                   (a["id"],a["name"],a["billing_group"],a["website"],a["evidence_url"],
                    a["kind"],a["status"],date_,a["note"]))
        db.execute("DELETE FROM commercial_app_tasks WHERE app_id=?", (a["id"],))
        db.many("INSERT INTO commercial_app_tasks VALUES (?,?)", [(a["id"],t) for t in a["tasks"]])
        # Each manifest lists the observed offerings of included apps, not the
        # whole provider catalog. Never leave withdrawn entries in that manifest.
        db.execute("DELETE FROM commercial_app_offers WHERE app_id=?", (a["id"],))
    for o in seed["offers"]:
        target = resolved.get((o["app_id"],o["offered_label"]))
        db.execute("INSERT INTO commercial_app_offers VALUES (?,?,?,?,?,?,?,?,?)",
                   (o["app_id"],o["offered_label"],o["provider"],
                    target if o["match"]=="documented_name" else None,
                    target if o["match"]=="candidate" else None,
                    o["match"],o["evidence_url"],date_,o["note"]))
    db.execute("INSERT INTO commercial_price_runs VALUES (?,?,?,?,?)",
               (run_id,date_,timestamp,seed["market"],seed["method"]))
    for group in {p["billing_group"] for p in seed["plans"]}:
        db.execute("INSERT INTO commercial_price_groups VALUES (?,?,?)", (run_id,group,"partial"))
    for p in seed["plans"]:
        db.execute("INSERT INTO commercial_monthly_plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (run_id,p["billing_group"],p["plan_name"],p["price_minor"],p["currency"],
                    p["price_kind"],p["allowance_quantity"],p["allowance_unit"],p["allowance_period"],
                    p["tax"],p["evidence_url"],p["note"]))
    for a in seed["api_pricing_sources"]:
        db.execute("""INSERT INTO commercial_api_pricing_sources VALUES (?,?,?,?)
                      ON CONFLICT(name) DO UPDATE SET pricing_url=excluded.pricing_url,
                      note=excluded.note,observed_on=excluded.observed_on
                      WHERE commercial_api_pricing_sources.observed_on<=excluded.observed_on""",
                   (a["name"],a["pricing_url"],a["note"],date_))
    return run_id


def summary(db):
    queries={
        "apps":"SELECT COUNT(*) FROM commercial_apps",
        "listed_apps":"SELECT COUNT(*) FROM commercial_apps WHERE status='listed'",
        "needs_verification":"SELECT COUNT(*) FROM commercial_apps WHERE status='needs_verification'",
        "retired_apps":"SELECT COUNT(*) FROM commercial_apps WHERE status='retired'",
        "advertised_offers":"SELECT COUNT(*) FROM commercial_app_offers",
        "documented_name_links":"SELECT COUNT(*) FROM commercial_app_offers WHERE match_status='documented_name'",
        "candidate_links":"SELECT COUNT(*) FROM commercial_app_offers WHERE match_status='candidate'",
        "not_in_catalog":"SELECT COUNT(*) FROM commercial_app_offers WHERE match_status='not_in_catalog'",
        "monthly_plan_facts":"SELECT COUNT(*) FROM commercial_current_plans",
        "billing_groups_with_prices":"SELECT COUNT(DISTINCT billing_group) FROM commercial_current_plans",
        "api_pricing_sources":"SELECT COUNT(*) FROM commercial_api_pricing_sources",
    }
    return {key:db.execute(sql).fetchone()[0] for key,sql in queries.items()}


def export(db, out):
    out.mkdir(parents=True,exist_ok=True)
    queries={
        "applications.csv":"""SELECT a.*,b.pricing_url FROM commercial_apps a
                              JOIN commercial_billing_groups b USING(billing_group) ORDER BY a.name""",
        "app_model_offers.csv":"""SELECT a.name AS application,o.offered_label,o.provider,
                                  o.model_id,m.model_name,o.candidate_model_id,c.model_name AS candidate_name,
                                  o.match_status,o.evidence_url,o.observed_on,o.note
                                  FROM commercial_app_offers o JOIN commercial_apps a USING(app_id)
                                  LEFT JOIN catalog_models m ON m.model_id=o.model_id
                                  LEFT JOIN catalog_models c ON c.model_id=o.candidate_model_id
                                  ORDER BY a.name,o.offered_label""",
        "monthly_plans.csv":"""SELECT billing_group,plan_name,price_minor/100.0 AS price_monthly,
                               currency,price_kind,allowance_quantity,allowance_unit,allowance_period,
                               tax,market,observed_on,coverage,evidence_url,note
                               FROM commercial_current_plans ORDER BY billing_group,price_minor""",
        "api_pricing_sources.csv":"SELECT * FROM commercial_api_pricing_sources ORDER BY name",
    }
    for filename,query in queries.items():
        cursor=db.execute(query)
        with (out/filename).open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f)
            writer.writerow([c[0] for c in cursor.description])
            writer.writerows(cursor.fetchall())


def main():
    from collector import Database
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=ROOT/"data/faro.sqlite")
    parser.add_argument("--seed",type=Path,default=ROOT/"seeds/applications_2026-12-29.json")
    parser.add_argument("--output",type=Path,default=ROOT/"data/applications")
    args=parser.parse_args()
    if not args.db.is_file():
        parser.error("Existing model catalog required")
    seed=json.loads(args.seed.read_text(encoding="utf-8"))
    db=Database(args.db)
    try:
        initialize(db)
        ingest(db,seed)
        db.commit()
        export(db,args.output)
        print(json.dumps(summary(db),indent=2))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

if __name__=="__main__":
    main()
