"""FARO Collector v0.1: import the licensed Arena dataset, never scrape arena.ai."""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.request import Request, urlopen
import uuid

import catalog

DATASET = "lmarena-ai/leaderboard-dataset"
DATASET_URL = "https://huggingface.co/datasets/" + DATASET
API_URL = "https://huggingface.co/api/datasets/" + DATASET
LICENSE = "CC BY 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
TASKS = ("text_to_image", "image_edit", "text_to_video", "image_to_video", "video_edit")
FIELDS = ("model_name", "organization", "license", "rating", "rating_lower",
          "rating_upper", "variance", "vote_count", "rank", "category",
          "leaderboard_publish_date")
ROOT = Path(__file__).resolve().parent
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024

SCHEMA = """
CREATE TABLE IF NOT EXISTS ingestion_runs (
  run_id TEXT PRIMARY KEY, source TEXT NOT NULL, started_at TEXT NOT NULL,
  finished_at TEXT, revision TEXT, status TEXT NOT NULL, error TEXT
);
CREATE TABLE IF NOT EXISTS snapshots (
  snapshot_id TEXT PRIMARY KEY, source TEXT NOT NULL, task TEXT NOT NULL,
  sha256 TEXT NOT NULL, source_revision TEXT NOT NULL, source_url TEXT NOT NULL,
  license_name TEXT NOT NULL, license_url TEXT NOT NULL,
  overall_published_date TEXT NOT NULL, fetched_at TEXT NOT NULL, row_count INTEGER NOT NULL,
  UNIQUE(source,task,sha256)
);
CREATE TABLE IF NOT EXISTS observations (
  snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
  source_model_id TEXT NOT NULL, organization TEXT NOT NULL,
  model_name TEXT NOT NULL, model_license TEXT NOT NULL, category TEXT NOT NULL,
  published_date TEXT NOT NULL, rating DOUBLE PRECISION NOT NULL,
  rating_lower DOUBLE PRECISION NOT NULL, rating_upper DOUBLE PRECISION NOT NULL,
  variance DOUBLE PRECISION NOT NULL, vote_count INTEGER NOT NULL,
  rank INTEGER NOT NULL,
  PRIMARY KEY(snapshot_id,source_model_id,category,published_date)
);
CREATE TABLE IF NOT EXISTS active_snapshots (
  source TEXT NOT NULL, task TEXT NOT NULL,
  snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
  updated_at TEXT NOT NULL, PRIMARY KEY(source,task)
);
CREATE INDEX IF NOT EXISTS observations_model_idx ON observations(source_model_id);
CREATE INDEX IF NOT EXISTS snapshots_task_date_idx ON snapshots(source,task,overall_published_date);
"""

LATEST_SQL = """
SELECT s.source, s.task, o.category, o.source_model_id, o.organization, o.model_name,
       o.model_license, o.rating, o.rating_lower, o.rating_upper, o.variance,
       o.vote_count, o.rank, o.published_date, s.overall_published_date,
       s.fetched_at, s.source_url, s.source_revision, s.license_name, s.license_url
FROM active_snapshots a JOIN snapshots s ON s.snapshot_id=a.snapshot_id
JOIN observations o ON o.snapshot_id=s.snapshot_id
ORDER BY s.task, o.category, o.rank, o.model_name
"""


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def sha256(data: bytes):
    return hashlib.sha256(data).hexdigest()


def read_url(url: str, *, attempts=3) -> bytes:
    """Bound downloads and retry transient network failures, never use a website scraper."""
    for attempt in range(attempts):
        try:
            request = Request(url, headers={"User-Agent": "FARO-academic-collector/0.1"})
            with urlopen(request, timeout=45) as response:
                data = response.read(MAX_DOWNLOAD_BYTES + 1)
            if len(data) > MAX_DOWNLOAD_BYTES:
                raise ValueError(f"Download exceeds configured limit: {url}")
            return data
        except (OSError, TimeoutError) as exc:
            if attempt == attempts - 1:
                raise RuntimeError(f"Unable to download {url}") from exc
            time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


def source_revision():
    meta = json.loads(read_url(API_URL))
    revision = meta.get("sha", "")
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Arena dataset revision missing or invalid")
    if meta.get("cardData", {}).get("license", "").lower() != "cc-by-4.0":
        raise ValueError("Arena dataset license differs from verified CC BY 4.0; stop")
    return revision


@dataclass(frozen=True)
class Snapshot:
    task: str
    revision: str
    url: str
    checksum: str
    overall_date: str
    fetched_at: str
    rows: tuple[dict, ...]

    @property
    def id(self):
        return sha256(f"arena:{self.task}:{self.checksum}".encode())


def parse_snapshot(task: str, revision: str, url: str, raw: bytes) -> Snapshot:
    if task not in TASKS:
        raise ValueError(f"Unknown task: {task}")
    import pyarrow.parquet as pq
    table = pq.read_table(io.BytesIO(raw))
    if not set(FIELDS).issubset(table.column_names):
        raise ValueError(f"{task}: source schema changed")
    if not 0 < table.num_rows <= 100_000:
        raise ValueError(f"{task}: empty or unexpectedly large snapshot")
    seen = set()
    rows = []
    for record in table.select(FIELDS).to_pylist():
        for key in ("model_name", "organization", "license", "category", "leaderboard_publish_date"):
            if not isinstance(record[key], str) or not record[key].strip():
                raise ValueError(f"{task}: invalid {key}")
        published = date.fromisoformat(record["leaderboard_publish_date"])
        if published > datetime.now(timezone.utc).date():
            raise ValueError(f"{task}: future publication date")
        for key in ("rating", "rating_lower", "rating_upper", "variance"):
            if not isinstance(record[key], (int, float)) or not math.isfinite(record[key]):
                raise ValueError(f"{task}: invalid {key}")
        if not record["rating_lower"] <= record["rating"] <= record["rating_upper"] or record["variance"] < 0:
            raise ValueError(f"{task}: invalid confidence interval or variance")
        if not isinstance(record["vote_count"], int) or record["vote_count"] < 0:
            raise ValueError(f"{task}: invalid vote count")
        if not isinstance(record["rank"], int) or record["rank"] < 1:
            raise ValueError(f"{task}: invalid rank")
        # Never fuzzy-match versions or aliases during ingestion.
        model_id = sha256(json.dumps(["arena", record["organization"], record["model_name"]],
                                     ensure_ascii=False, separators=(",", ":")).encode())
        key = (model_id, record["category"], record["leaderboard_publish_date"])
        if key in seen:
            raise ValueError(f"{task}: duplicate source observation")
        seen.add(key)
        rows.append(dict(record, source_model_id=model_id))
    overall_dates = {r["leaderboard_publish_date"] for r in rows if r["category"] == "overall"}
    if not overall_dates:
        raise ValueError(f"{task}: overall category missing")
    return Snapshot(task, revision, url, sha256(raw), max(overall_dates), utcnow(), tuple(rows))


def download_snapshot(task, revision):
    url = f"{DATASET_URL}/resolve/{revision}/{task}/latest-00000-of-00001.parquet"
    return parse_snapshot(task, revision, url, read_url(url))


class Database:
    """SQLite in development; optional PostgreSQL (Supabase) via a server-side DSN."""
    def __init__(self, path: Path, dsn: str | None = None):
        self.pg = bool(dsn)
        if self.pg:
            import psycopg
            self.conn = psycopg.connect(dsn)
            self.execute("CREATE SCHEMA IF NOT EXISTS faro_collector")
            self.execute("REVOKE ALL ON SCHEMA faro_collector FROM PUBLIC")
            self.execute("SET search_path TO faro_collector")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(path)
            self.execute("PRAGMA foreign_keys=ON")
        for statement in SCHEMA.split(";"):
            if statement.strip():
                self.execute(statement)
        catalog.initialize(self)
        self.conn.commit()

    def execute(self, sql, args=()):
        return self.conn.execute(sql.replace("?", "%s") if self.pg else sql, args)

    def many(self, sql, args):
        cursor = self.conn.cursor()
        try:
            cursor.executemany(sql.replace("?", "%s") if self.pg else sql, args)
        finally:
            cursor.close()

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


def sync(db: Database, snapshots, revision, run_id):
    """Atomic across all tasks. Never replace a newer snapshot with an older one."""
    if len(snapshots) != len(TASKS) or {s.task for s in snapshots} != set(TASKS):
        raise ValueError("Incomplete batch: keep last verified data")
    if any(s.revision != revision for s in snapshots):
        raise ValueError("Batch uses inconsistent upstream revisions")
    for s in snapshots:
        old = db.execute("""SELECT s.overall_published_date FROM active_snapshots a
                         JOIN snapshots s ON s.snapshot_id=a.snapshot_id
                         WHERE a.source=? AND a.task=?""", ("arena", s.task)).fetchone()
        if old and s.overall_date < old[0]:
            raise ValueError(f"{s.task}: snapshot would regress from {old[0]} to {s.overall_date}")
        exists = db.execute("SELECT 1 FROM snapshots WHERE snapshot_id=?", (s.id,)).fetchone()
        if not exists:
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (s.id, "arena", s.task, s.checksum, s.revision, s.url, LICENSE,
                        LICENSE_URL, s.overall_date, s.fetched_at, len(s.rows)))
            db.many("""INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    [(s.id, r["source_model_id"], r["organization"], r["model_name"],
                      r["license"], r["category"], r["leaderboard_publish_date"], r["rating"],
                      r["rating_lower"], r["rating_upper"], r["variance"], r["vote_count"],
                      r["rank"]) for r in s.rows])
        db.execute("""INSERT INTO active_snapshots(source,task,snapshot_id,updated_at) VALUES (?,?,?,?)
                    ON CONFLICT(source,task) DO UPDATE SET snapshot_id=excluded.snapshot_id,
                    updated_at=excluded.updated_at WHERE active_snapshots.snapshot_id<>excluded.snapshot_id""",
                   ("arena", s.task, s.id, utcnow()))
    catalog.sync_arena(db)
    db.execute("UPDATE ingestion_runs SET status=?,revision=?,finished_at=? WHERE run_id=?",
               ("success", revision, utcnow(), run_id))
    db.commit()


def run(db: Database):
    run_id = str(uuid.uuid4())
    db.execute("INSERT INTO ingestion_runs(run_id,source,started_at,status) VALUES (?,?,?,?)",
               (run_id, "arena", utcnow(), "running"))
    db.commit()
    revision = None
    try:
        revision = source_revision()
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            snapshots = list(pool.map(lambda task: download_snapshot(task, revision), TASKS))
        sync(db, snapshots, revision, run_id)
    except Exception as exc:
        db.rollback()
        # Errors never activate partial snapshots or turn missing observations into zero.
        db.execute("UPDATE ingestion_runs SET finished_at=?,status=?,revision=?,error=? WHERE run_id=?",
                   (utcnow(), "failed", revision, str(exc)[:500], run_id))
        db.commit()
        raise
    return run_id


def export(db: Database, output: Path):
    cursor = db.execute(LATEST_SQL)
    columns = [c[0] for c in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    overall = [r for r in rows if r["category"] == "overall"]
    dates = {}
    for task in TASKS:
        dates[task] = {
            "rows": sum(r["task"] == task for r in rows),
            "overall_models": sum(r["task"] == task for r in overall),
            "overall_published_date": next((r["overall_published_date"] for r in rows if r["task"] == task), None),
        }
    summary = {
        "source": "Arena Leaderboard Dataset",
        "source_url": DATASET_URL,
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "generated_at": utcnow(),
        "active_observations": len(rows),
        "unique_source_models": len({r["source_model_id"] for r in rows}),
        "unique_overall_source_models": len({r["source_model_id"] for r in overall}),
        "overall_observations": len(overall),
        "total_historical_observations": db.execute("SELECT COUNT(*) FROM observations").fetchone()[0],
        "categories_older_than_task_overall": sum(r["published_date"] < r["overall_published_date"] for r in rows),
        "coverage": dates,
        "notes": "Original scores; no FARO score, no cross-source matching, no pricing or usage claims.",
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, records in (("arena_latest.csv", rows), ("arena_overall.csv", overall)):
        with (output / name).open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=columns)
            writer.writeheader()
            writer.writerows(records)
    (output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    (output / "ATTRIBUTION.txt").write_text(
        f"Arena Leaderboard Dataset\n{DATASET_URL}\n{LICENSE}: {LICENSE_URL}\n"
        "Imported and reformatted by FARO. Source scores unchanged. No endorsement implied.\n"
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "faro.sqlite")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "export")
    parser.add_argument("--postgres", action="store_true", help="Use FARO_DATABASE_URL from environment")
    parser.add_argument("--export-only", action="store_true", help="Export existing last verified snapshot")
    args = parser.parse_args()
    dsn = os.environ.get("FARO_DATABASE_URL") if args.postgres else None
    if args.postgres and not dsn:
        parser.error("--postgres requires FARO_DATABASE_URL")
    db = Database(args.db, dsn)
    try:
        if not args.export_only:
            run(db)
        print(json.dumps(export(db, args.output), indent=2, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never print a DB connection string or its credentials.
        print(f"Collector failed: {type(error).__name__}. Check source or DB configuration.", file=sys.stderr)
        sys.exit(1)
