"""Public API price-component acquisition. GET only; never generates media."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import csv
import hashlib
import json
from pathlib import Path
import re
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import uuid

import catalog
from collector import Database, ROOT, utcnow

BASE = "https://openrouter.ai"
IMAGE_URL = BASE + "/api/v1/images/models"
VIDEO_URL = BASE + "/api/v1/videos/models"
DOCS = BASE + "/docs/api_reference/models"
RUNWAY_URL = "https://docs.dev.runwayml.com/guides/pricing/"
SCHEMA = """
CREATE TABLE IF NOT EXISTS api_price_snapshots (
    snapshot_id TEXT PRIMARY KEY, source TEXT NOT NULL, observed_at TEXT NOT NULL,
    source_url TEXT NOT NULL, model_count INTEGER NOT NULL, component_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS api_price_models (
    snapshot_id TEXT NOT NULL REFERENCES api_price_snapshots(snapshot_id),
    source_model_id TEXT NOT NULL, category TEXT NOT NULL, upstream_id TEXT NOT NULL,
    upstream_name TEXT NOT NULL, capabilities_json TEXT NOT NULL, evidence_url TEXT NOT NULL,
    PRIMARY KEY(snapshot_id,source_model_id)
);
CREATE TABLE IF NOT EXISTS api_price_components (
    snapshot_id TEXT NOT NULL, source_model_id TEXT NOT NULL, provider TEXT NOT NULL,
    component_no INTEGER NOT NULL, original_key TEXT NOT NULL, unit TEXT NOT NULL,
    variant TEXT, original_value TEXT NOT NULL, original_currency TEXT NOT NULL,
    usd_per_unit TEXT NOT NULL, billing_notes TEXT NOT NULL,
    PRIMARY KEY(snapshot_id,source_model_id,provider,component_no),
    FOREIGN KEY(snapshot_id,source_model_id) REFERENCES api_price_models(snapshot_id,source_model_id)
);
CREATE TABLE IF NOT EXISTS api_price_active (
    source TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES api_price_snapshots(snapshot_id)
);
"""
CURRENT = """
SELECT s.source,s.observed_at,m.category,m.upstream_id,m.upstream_name,
       c.provider,c.original_key,c.unit,c.variant,c.original_value,c.original_currency,
       c.usd_per_unit,c.billing_notes,m.evidence_url,cm.model_id,cm.link_status
FROM api_price_active a JOIN api_price_snapshots s ON s.snapshot_id=a.snapshot_id
JOIN api_price_models m ON m.snapshot_id=s.snapshot_id
JOIN api_price_components c ON c.snapshot_id=m.snapshot_id AND c.source_model_id=m.source_model_id
LEFT JOIN catalog_source_models cm ON cm.source=s.source AND cm.source_model_id=m.source_model_id
"""
SOURCE_META = {
    "openrouter_price": ("OpenRouter API", DOCS),
    "runway_price": ("Runway API", RUNWAY_URL),
}
_RATE_LOCK = threading.Lock()
_NEXT_CALL = 0.0


def initialize(db):
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)
    for source, (label, url) in SOURCE_META.items():
        db.execute("INSERT INTO catalog_sources VALUES (?,?,?) ON CONFLICT(source) DO NOTHING",
                   (source, label, url))
    prefix = "CREATE OR REPLACE VIEW" if db.pg else "CREATE VIEW IF NOT EXISTS"
    db.execute(prefix + " api_price_current AS " + CURRENT)


def money(value):
    if isinstance(value, bool):
        raise ValueError("Invalid price")
    n = Decimal(str(value))
    if not n.is_finite() or n < 0:
        raise ValueError("Invalid price")
    return n


def get_json(url):
    """Documented, unauthenticated GET only; conservative shared request pacing."""
    global _NEXT_CALL
    if not url.startswith(BASE + "/api/v1/"):
        raise ValueError("Unexpected pricing URL")
    for attempt in range(3):
        with _RATE_LOCK:
            time.sleep(max(0, _NEXT_CALL - time.monotonic()))
            _NEXT_CALL = time.monotonic() + 0.35
        try:
            request = Request(url, headers={"User-Agent": "FARO-academic-collector/0.2",
                                            "Accept": "application/json"})
            with urlopen(request, timeout=30) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("Catalog response too large")
            return json.loads(raw, parse_float=Decimal)
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            delay = exc.headers.get("Retry-After", "")
            wait = int(delay) if delay.isdigit() else 2 ** (attempt + 1)
            if wait > 90:
                raise RuntimeError("Pricing source requested a longer retry interval") from exc
            with _RATE_LOCK:
                _NEXT_CALL = max(_NEXT_CALL, time.monotonic() + wait)
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("Pricing request failed")


def model_list(payload):
    rows = payload.get("data")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty or invalid catalog")
    ids = set()
    for row in rows:
        mid = row["id"]
        if not re.fullmatch(r"[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+(?::[a-zA-Z0-9._-]+)?", mid):
            raise ValueError("Invalid model ID")
        if mid in ids or not row.get("name"):
            raise ValueError("Duplicate or unnamed model")
        ids.add(mid)
    return rows


def component(provider, key, unit, value, currency="USD", variant=None, notes=""):
    amount = money(value)
    if currency not in ("USD", "USD_cents", "Runway_credits"):
        raise ValueError("Unknown currency")
    usd = amount / 100 if currency != "USD" else amount
    return (provider, key, unit, variant, str(amount), currency, str(usd), notes)


def base_model(category, row, url, components):
    mid = row["id"]
    publisher, slug = mid.split("/", 1)
    name = row["name"]
    # Documented list uses Publisher: Model. Preserve full name in observations.
    local_label = name.split(": ", 1)[-1]
    # Keep mutable model display labels out of the source ID only insofar as
    # upstream identity is stable; changed labels fail the catalog validator.
    caps = {k: row[k] for k in ("supported_parameters", "supported_durations",
            "supported_resolutions", "supported_tasks", "generate_audio",
            "required_input_modalities", "supported_qualities") if k in row}
    return dict(category=category, upstream_id=mid, name=name, publisher=publisher,
                label=local_label, evidence=url, capabilities=caps,
                source_id=category + ":" + mid, components=components)


def parse_image(row, payload, url):
    if payload.get("id") != row["id"] or not isinstance(payload.get("endpoints"), list):
        raise ValueError("Invalid image endpoint response")
    components = []
    providers = set()
    for ep in payload["endpoints"]:
        provider = ep.get("provider_tag") or ep.get("provider_slug")
        if not isinstance(provider, str) or not provider or provider in providers:
            raise ValueError("Ambiguous image endpoint provider")
        providers.add(provider)
        prices = ep.get("pricing")
        if not isinstance(prices, list):
            raise ValueError("Invalid image price array")
        for p in prices:
            key, unit = p["billable"], p["unit"]
            if not isinstance(key, str) or not key or not isinstance(unit, str) or not unit:
                raise ValueError("Invalid image billing unit")
            components.append(component(provider, key, unit, p["cost_usd"],
                variant=p.get("variant"), notes="Listed billing component; endpoint conditions and additional components may apply."))
    return base_model("image", row, url, components)


def parse_video(row):
    skus = row.get("pricing_skus")
    if skus is None:
        skus = {}
    if not isinstance(skus, dict):
        raise ValueError("Invalid video price SKU map")
    components = []
    for key, value in skus.items():
        if not isinstance(key, str) or not key:
            raise ValueError("Invalid video SKU")
        # Do not infer input/output unit beyond the original SKU; names and
        # exact decimal value preserved. OpenRouter documents cents in key.
        components.append(component("representative_endpoint", key, "sku:" + key, value,
                                    "USD_cents" if "cents" in key else "USD",
                                    notes="Representative endpoint; duration minimum, input and routing charges may apply."))
    return base_model("video", row, VIDEO_URL, components)


def collect_openrouter(fetch=get_json):
    images = model_list(fetch(IMAGE_URL))
    videos = model_list(fetch(VIDEO_URL))
    def one(row):
        url = IMAGE_URL + "/" + row["id"] + "/endpoints"
        return parse_image(row, fetch(url), url)
    # Complete snapshot or no activation: missing models are not zero-priced.
    with ThreadPoolExecutor(max_workers=3) as pool:
        out = list(pool.map(one, images))
    return out + [parse_video(row) for row in videos]


def runway_seed():
    # Direct published pricing, 1 credit = USD 0.01; observed 2026-12-29.
    rows = [
        ("muse_video_2", "Muse Video 2", "meta", "video", "output_second", 8, "720p"),
        ("gen4_image", "Runway Gen-4 Image", "runway", "image", "output_image", 5, "720p"),
        ("gen4_image", "Runway Gen-4 Image", "runway", "image", "output_image", 8, "1080p"),
        ("gen4_image_turbo", "Runway Gen-4 Image Turbo", "runway", "image", "output_image", 2, None),
        ("muse_image", "Muse Image", "meta", "image", "output_image", 1, None),
        ("muse_image_2", "Muse Image 2", "meta", "image", "output_image", 1, None),
        ("krea_image_3", "Krea Image 3", "krea", "image", "output_image", 6, None),
        ("seedream5_pro", "Seedream 5 Pro", "bytedance", "image", "output_image", 5, "1K"),
        ("seedream5_pro", "Seedream 5 Pro", "bytedance", "image", "output_image", 9, "2K"),
        ("seedream5_lite", "Seedream 5 Lite", "bytedance", "image", "output_image", 4, None),
        ("seedream5_flash", "Seedream 5 Flash", "bytedance", "image", "output_image", 2, None),
        ("gemini_image3_pro", "Gemini 3 Pro Image", "google", "image", "output_image", 20, "1K/2K"),
        ("gemini_image3_pro", "Gemini 3 Pro Image", "google", "image", "output_image", 40, "4K"),
        ("gemini_image3.1_flash", "Gemini 3.1 Flash Image", "google", "image", "output_image", 5, "512px"),
        ("gemini_image3.1_flash", "Gemini 3.1 Flash Image", "google", "image", "output_image", 7, "1K"),
        ("gemini_image3.1_flash", "Gemini 3.1 Flash Image", "google", "image", "output_image", 11, "2K"),
        ("gemini_image3.1_flash", "Gemini 3.1 Flash Image", "google", "image", "output_image", 16, "4K"),
        ("gemini_image3.1_flash_lite", "Gemini 3.1 Flash Lite Image", "google", "image", "output_image", 4, "1K"),
        ("gen4.5", "Runway Gen-4.5", "runway", "video", "output_second", 12, None),
        ("gen4_turbo", "Runway Gen-4 Turbo", "runway", "video", "output_second", 5, None),
        ("veo3.1", "Veo 3.1 (Audio)", "google", "video", "output_second", 40, "audio"),
        ("veo3.1", "Veo 3.1 (no audio)", "google", "video", "output_second", 20, "no_audio"),
        ("veo3.1_fast", "Veo 3.1 Fast (Audio)", "google", "video", "output_second", 15, "audio"),
        ("veo3.1_fast", "Veo 3.1 Fast (no audio)", "google", "video", "output_second", 10, "no_audio"),
    ]
    result = []
    for mid, label, publisher, category, unit, credits, variant in rows:
        result.append(dict(category=category, upstream_id=mid, name=label, publisher=publisher,
            label=label, evidence=RUNWAY_URL, capabilities={}, source_id=category+":"+mid+":"+str(variant),
            components=[component("runway", "official_list", unit, credits, "Runway_credits",
                variant, "Published credits per stated output unit; 1 credit = USD 0.01; no generation made. Check request parameters and tax.")]))
    return result


def ingest(db, source, models, observed_at=None):
    if source not in SOURCE_META or not models:
        raise ValueError("Unknown source or empty snapshot")
    initialize(db)
    at = observed_at or utcnow()
    # Idempotent for a fixed observation date/content; history retained across days.
    sid = hashlib.sha256(json.dumps([source,at,models], sort_keys=True, default=str).encode()).hexdigest()
    component_count = sum(len(m["components"]) for m in models)
    if component_count == 0:
        raise ValueError("No price components")
    try:
        db.execute("INSERT INTO api_price_snapshots VALUES (?,?,?,?,?,?) ON CONFLICT(snapshot_id) DO NOTHING",
                   (sid,source,at,SOURCE_META[source][1],len(models),component_count))
        for m in models:
            catalog.register_source_model(db,source,m["source_id"],m["publisher"],m["label"],at=at)
            db.execute("INSERT INTO api_price_models VALUES (?,?,?,?,?,?,?) ON CONFLICT(snapshot_id,source_model_id) DO NOTHING",
                       (sid,m["source_id"],m["category"],m["upstream_id"],m["name"],
                        json.dumps(m["capabilities"],default=str,sort_keys=True),m["evidence"]))
            for i,c in enumerate(m["components"]):
                provider,key,unit,variant,amount,currency,usd,notes=c
                db.execute("INSERT INTO api_price_components VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(snapshot_id,source_model_id,provider,component_no) DO NOTHING",
                           (sid,m["source_id"],provider,i,key,unit,variant,amount,currency,usd,notes))
        catalog.refresh_candidates(db)
        old = db.execute("SELECT s.observed_at FROM api_price_active a JOIN api_price_snapshots s ON a.snapshot_id=s.snapshot_id WHERE a.source=?", (source,)).fetchone()
        if not old or at >= old[0]:
            db.execute("INSERT INTO api_price_active VALUES (?,?) ON CONFLICT(source) DO UPDATE SET snapshot_id=excluded.snapshot_id", (source,sid))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"source":source,"models":len(models),"components":component_count,"snapshot":sid}



def estimate_runway(db, upstream_id, category, variant, quantity):
    """Estimate a single-output request from documented simple Runway rates.

    No token rates, alternative provider prices or incomplete SKU bundles are
    treated as a finished quote. Explicit quantity and variant required.
    """
    if category not in ("image", "video"):
        raise ValueError("Invalid media category")
    qty=money(quantity)
    if qty<=0 or (category=="image" and qty!=qty.to_integral_value()):
        raise ValueError("Invalid output quantity")
    rows=db.execute("""SELECT usd_per_unit,unit,observed_at,evidence_url FROM api_price_current
                       WHERE source='runway_price' AND upstream_id=? AND category=?
                         AND (variant=? OR (variant IS NULL AND ? IS NULL))""",
                    (upstream_id,category,variant,variant)).fetchall()
    if len(rows)!=1 or rows[0][1] != ("output_image" if category=="image" else "output_second"):
        raise ValueError("No matching simple listed rate; exact settings must be specified")
    rate,unit,at,url=rows[0]
    return {"source":"Runway","model":upstream_id,"category":category,"variant":variant,
            "quantity":str(qty),"unit":unit,"usd":str(Decimal(rate)*qty),
            "observed_at":at,"evidence_url":url,
            "status":"conditional_list_price_estimate",
            "notes":"Output-only listed price; request feasibility, taxes and actual invoice not verified."}


def export(db, out):
    initialize(db)
    out.parent.mkdir(parents=True,exist_ok=True)
    cur=db.execute("SELECT * FROM api_price_current ORDER BY source,category,upstream_id,provider,original_key,variant")
    with out.open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.writer(file)
        w.writerow([c[0] for c in cur.description])
        w.writerows(cur)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=ROOT/"data/faro.sqlite")
    parser.add_argument("--export-only",action="store_true")
    args=parser.parse_args()
    db=Database(args.db)
    try:
        if not args.export_only:
            print(ingest(db,"runway_price",runway_seed(),"2026-12-29"),flush=True)
            print(ingest(db,"openrouter_price",collect_openrouter()),flush=True)
        export(db,ROOT/"data/advanced/api_prices.csv")
    finally:
        db.close()

if __name__=="__main__":
    main()
