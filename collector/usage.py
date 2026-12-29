"""Store attributed public usage observations, not quality scores or unique users."""
from __future__ import annotations

import argparse
import csv
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

import catalog
from collector import Database, ROOT

SEED = ROOT / "seeds/openrouter_usage_2026-12-29.json"
SOURCE = "openrouter_usage"
URLS = {"image":"https://openrouter.ai/rankings/image",
        "video":"https://openrouter.ai/rankings/video"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_snapshots (
    snapshot_id TEXT PRIMARY KEY, source TEXT NOT NULL, category TEXT NOT NULL,
    observed_date TEXT NOT NULL, window_start TEXT NOT NULL, window_end TEXT NOT NULL,
    metric TEXT NOT NULL, coverage TEXT NOT NULL, source_url TEXT NOT NULL,
    license_name TEXT NOT NULL, license_url TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_observations (
    snapshot_id TEXT NOT NULL REFERENCES usage_snapshots(snapshot_id),
    source_model_id TEXT NOT NULL, publisher TEXT NOT NULL, model_label TEXT NOT NULL,
    rank INTEGER NOT NULL, displayed_count TEXT NOT NULL, approximate_count BIGINT NOT NULL,
    PRIMARY KEY(snapshot_id,rank), UNIQUE(snapshot_id,source_model_id)
);
CREATE TABLE IF NOT EXISTS usage_active (
    source TEXT NOT NULL, category TEXT NOT NULL,
    snapshot_id TEXT NOT NULL REFERENCES usage_snapshots(snapshot_id),
    PRIMARY KEY(source,category)
);
CREATE TABLE IF NOT EXISTS usage_source_registry (
    source TEXT PRIMARY KEY, metric TEXT NOT NULL, url TEXT NOT NULL,
    automation_status TEXT NOT NULL, reason TEXT NOT NULL
);
"""
CURRENT = """
SELECT s.source,s.category,s.observed_date,s.window_start,s.window_end,s.metric,s.coverage,
       o.publisher,o.model_label,o.rank,o.displayed_count,o.approximate_count,
       s.source_url,s.license_name,s.license_url,m.model_id,m.link_status
FROM usage_active a JOIN usage_snapshots s ON s.snapshot_id=a.snapshot_id
JOIN usage_observations o ON o.snapshot_id=s.snapshot_id
LEFT JOIN catalog_source_models m ON m.source=s.source AND m.source_model_id=o.source_model_id
"""


def initialize(db):
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)
    db.execute("INSERT INTO catalog_sources VALUES (?,?,?) ON CONFLICT(source) DO NOTHING",
               (SOURCE,"OpenRouter media rankings","https://openrouter.ai/rankings/image"))
    rows = [
        (SOURCE,"weekly_media_requests","https://openrouter.ai/docs/cookbook/administration/data-api",
         "snapshot_only","Public media rankings CC BY 4.0; documented rankings-daily API measures token counts, not media requests. No verified permitted automated media endpoint."),
        ("replicate_usage","cumulative_model_run_count","https://replicate.com/docs/reference/http#get-a-model",
         "pending_access_and_rights","Token and reuse scope not verified. Different coverage and cumulative period. No observations."),
    ]
    db.many("INSERT INTO usage_source_registry VALUES (?,?,?,?,?) ON CONFLICT(source) DO UPDATE SET metric=excluded.metric,url=excluded.url,automation_status=excluded.automation_status,reason=excluded.reason",rows)
    prefix = "CREATE OR REPLACE VIEW" if db.pg else "CREATE VIEW IF NOT EXISTS"
    db.execute(prefix+" usage_current AS "+CURRENT)


def parse_count(value):
    match=re.fullmatch(r"(\d+(?:\.\d+)?)([KMB]?)",value)
    if not match:
        raise ValueError("Invalid displayed request count")
    result=Decimal(match[1])*{"":1,"K":1000,"M":1000000,"B":1000000000}[match[2]]
    if result != result.to_integral_value() or result <= 0 or result >= 2**63:
        raise ValueError("Invalid request count")
    return int(result)


def ingest(db,seed):
    if (seed["source"],seed["license"],seed["license_url"],seed["metric"],seed["window_days"]) != (
        "OpenRouter","CC BY 4.0","https://creativecommons.org/licenses/by/4.0/","requests",7):
        raise ValueError("Invalid source, license or metric")
    end=date.fromisoformat(seed["window_end"])
    observed=date.fromisoformat(seed["observed_date"])
    if observed<end or set(seed["categories"])!=set(URLS):
        raise ValueError("Invalid date or media coverage")
    start=end-timedelta(days=6)
    initialize(db)
    try:
        counts={}
        for category,batch in seed["categories"].items():
            if batch["url"] != URLS[category] or not batch["rows"]:
                raise ValueError("Incorrect source or empty rows")
            sid=hashlib.sha256(json.dumps([category,seed["observed_date"],seed["window_end"],batch],sort_keys=True).encode()).hexdigest()
            db.execute("INSERT INTO usage_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(snapshot_id) DO NOTHING",
                (sid,SOURCE,category,seed["observed_date"],start.isoformat(),end.isoformat(),
                 "requests",seed["coverage"],batch["url"],seed["license"],seed["license_url"]))
            previous=None
            identities=set()
            for rank,(publisher,label,displayed) in enumerate(batch["rows"],1):
                count=parse_count(displayed)
                if previous is not None and count>previous:
                    raise ValueError("Requests not in descending rank order")
                previous=count
                mid=category+":"+hashlib.sha256(json.dumps([publisher,label],ensure_ascii=False).encode()).hexdigest()[:32]
                if mid in identities:
                    raise ValueError("Duplicate usage identity")
                identities.add(mid)
                catalog.register_source_model(db,SOURCE,mid,publisher,label,at=seed["observed_date"])
                db.execute("INSERT INTO usage_observations VALUES (?,?,?,?,?,?,?) ON CONFLICT(snapshot_id,rank) DO NOTHING",
                           (sid,mid,publisher,label,rank,displayed,count))
            old=db.execute("""SELECT s.window_end,s.observed_date FROM usage_active a JOIN usage_snapshots s
                            ON a.snapshot_id=s.snapshot_id WHERE a.source=? AND a.category=?""",
                           (SOURCE,category)).fetchone()
            if not old or (end.isoformat(),observed.isoformat())>=tuple(old):
                db.execute("INSERT INTO usage_active VALUES (?,?,?) ON CONFLICT(source,category) DO UPDATE SET snapshot_id=excluded.snapshot_id",
                           (SOURCE,category,sid))
            counts[category]=len(batch["rows"])
        catalog.refresh_candidates(db)
        db.commit()
        return counts
    except Exception:
        db.rollback()
        raise


def export(db,out):
    initialize(db)
    out.parent.mkdir(parents=True,exist_ok=True)
    cur=db.execute("SELECT * FROM usage_current ORDER BY category,rank")
    with out.open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.writer(file)
        w.writerow([c[0] for c in cur.description])
        w.writerows(cur)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=ROOT/"data/faro.sqlite")
    parser.add_argument("--seed",type=Path,default=SEED)
    parser.add_argument("--export-only",action="store_true")
    args=parser.parse_args()
    db=Database(args.db)
    try:
        if not args.export_only:
            print(ingest(db,json.loads(args.seed.read_text(encoding="utf-8"))))
        export(db,ROOT/"data/usage/openrouter_usage.csv")
    finally:
        db.close()

if __name__=="__main__":
    main()
