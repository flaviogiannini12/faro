"""Optional Artificial Analysis free API adapter. Live execution requires written consent."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, HTTPRedirectHandler, build_opener

BASE = "https://artificialanalysis.ai/api/v2/media"
BENCHMARKS = {
    "text-to-image": ("text-to-image", "not_applicable"),
    "image-editing": ("image-editing", "not_applicable"),
    "text-to-video": ("text-to-video", "silent"),
    "image-to-video": ("image-to-video", "silent"),
    "text-to-video-audio": ("text-to-video", "audio"),
    "image-to-video-audio": ("image-to-video", "audio"),
}
PRIVATE_DIR = Path(__file__).resolve().parent / "data" / "private"
TERMS = "https://artificialanalysiscdn.com/legal/ProDataPlatformTerms.pdf"


class ImportFailure(Exception):
    pass


def endpoint(benchmark):
    if benchmark not in BENCHMARKS:
        raise ImportFailure("Unknown benchmark")
    return f"{BASE}/{benchmark}/models/free"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ImportFailure("Unexpected API redirect; request stopped")


def authorization_digest(permission_file, confirmed):
    if not confirmed or permission_file is None:
        raise ImportFailure("Written consent covering the FARO use case is required.")
    path = Path(permission_file)
    try:
        evidence = path.read_bytes()
    except OSError:
        raise ImportFailure("Written consent file cannot be read.") from None
    if not evidence.strip():
        raise ImportFailure("Written consent file is empty.")
    # This is an audit reference, not a verification of the legal scope.
    return hashlib.sha256(evidence).hexdigest()


def fetch(benchmark, key):
    request = Request(endpoint(benchmark), headers={
        "x-api-key": key, "Accept": "application/json",
        "User-Agent": "FARO-collector/1.0",
    })
    try:
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            content = response.read(10_000_001)
            if len(content) > 10_000_000:
                raise ImportFailure("Response size limit exceeded")
            return json.loads(content)
    except HTTPError as exc:
        raise ImportFailure(f"{benchmark}: HTTP {exc.code}; stopped") from None
    except (URLError, TimeoutError, ValueError):
        raise ImportFailure(f"{benchmark}: network or JSON error") from None


def required_string(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ImportFailure(f"Missing/invalid {key}")
    return value


def number(value, field, nullable=False):
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ImportFailure(f"Invalid {field}")
    if not math.isfinite(value):
        raise ImportFailure(f"Nonfinite {field}")
    return float(value)


def validate(payload):
    if not isinstance(payload, dict) or payload.get("tier") not in {"free", "pro", "commercial"}:
        raise ImportFailure("Unexpected response tier")
    rows = payload.get("data")
    if not isinstance(rows, list) or not rows:
        raise ImportFailure("Missing or empty benchmark; previous snapshot retained")
    clean, ids = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ImportFailure("Invalid observation")
        model_id = required_string(row, "id")
        if model_id in ids:
            raise ImportFailure("Duplicate source model ID")
        ids.add(model_id)
        creator = row.get("model_creator")
        if not isinstance(creator, dict) or "ci_95" not in row:
            raise ImportFailure("Missing creator or confidence interval field")
        ci = number(row["ci_95"], "ci_95", nullable=True)
        if ci is not None and ci < 0:
            raise ImportFailure("Negative confidence interval")
        clean.append((
            model_id, required_string(row, "name"), required_string(row, "slug"),
            required_string(creator, "id"), required_string(creator, "name"),
            number(row.get("elo"), "elo"), ci,
        ))
    return payload["tier"], sorted(clean)


SCHEMA = """
CREATE TABLE IF NOT EXISTS aa_runs (
  id INTEGER PRIMARY KEY, fetched_at TEXT NOT NULL, permission_sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS aa_snapshots (
  id INTEGER PRIMARY KEY, benchmark TEXT NOT NULL, task TEXT NOT NULL,
  audio_mode TEXT NOT NULL, endpoint TEXT NOT NULL, tier TEXT NOT NULL,
  digest TEXT NOT NULL, first_seen_at TEXT NOT NULL,
  UNIQUE(benchmark, digest)
);
CREATE TABLE IF NOT EXISTS aa_observations (
  snapshot_id INTEGER NOT NULL REFERENCES aa_snapshots(id),
  model_id TEXT NOT NULL, model_name TEXT NOT NULL, model_slug TEXT NOT NULL,
  creator_id TEXT NOT NULL, creator_name TEXT NOT NULL, elo REAL NOT NULL,
  ci_95 REAL, PRIMARY KEY(snapshot_id, model_id)
);
CREATE TABLE IF NOT EXISTS aa_run_snapshots (
  run_id INTEGER NOT NULL REFERENCES aa_runs(id),
  benchmark TEXT NOT NULL, snapshot_id INTEGER NOT NULL REFERENCES aa_snapshots(id),
  PRIMARY KEY(run_id, benchmark)
);
CREATE VIEW IF NOT EXISTS aa_latest AS
SELECT s.benchmark, s.task, s.audio_mode, s.endpoint, s.tier,
       r.fetched_at, o.model_id, o.model_name, o.model_slug,
       o.creator_id, o.creator_name, o.elo, o.ci_95
FROM aa_run_snapshots l JOIN aa_runs r ON r.id=l.run_id
JOIN aa_snapshots s ON s.id=l.snapshot_id
JOIN aa_observations o ON o.snapshot_id=s.id
WHERE r.id=(SELECT MAX(id) FROM aa_runs);
"""


def ingest(db, payloads, permission_sha256, fetched_at):
    """Atomic full-batch import; callers must enforce permissions before fetching."""
    if set(payloads) != set(BENCHMARKS):
        raise ImportFailure("Incomplete batch; previous snapshot retained")
    validated = {name: validate(payload) for name, payload in payloads.items()}
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    with db:
        run_id = db.execute(
            "INSERT INTO aa_runs(fetched_at, permission_sha256) VALUES (?,?)",
            (fetched_at, permission_sha256),
        ).lastrowid
        for benchmark, (tier, rows) in validated.items():
            task, audio_mode = BENCHMARKS[benchmark]
            digest = hashlib.sha256(json.dumps(
                [tier, rows], ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode()).hexdigest()
            db.execute("""
                INSERT OR IGNORE INTO aa_snapshots
                (benchmark,task,audio_mode,endpoint,tier,digest,first_seen_at)
                VALUES (?,?,?,?,?,?,?)
            """, (benchmark, task, audio_mode, endpoint(benchmark), tier, digest, fetched_at))
            snapshot_id = db.execute(
                "SELECT id FROM aa_snapshots WHERE benchmark=? AND digest=?",
                (benchmark, digest),
            ).fetchone()[0]
            db.executemany(
                "INSERT OR IGNORE INTO aa_observations VALUES (?,?,?,?,?,?,?,?)",
                [(snapshot_id, *row) for row in rows],
            )
            db.execute("INSERT INTO aa_run_snapshots VALUES (?,?,?)",
                       (run_id, benchmark, snapshot_id))
    return {name: len(rows) for name, (_, rows) in validated.items()}


def run_live(permission_file, confirmed, fetcher=fetch):
    permission_sha256 = authorization_digest(permission_file, confirmed)
    key = os.environ.get("AA_API_KEY", "").strip()
    if not key:
        raise ImportFailure("AA_API_KEY is missing from the server environment.")
    payloads = {name: fetcher(name, key) for name in BENCHMARKS}
    # Validate everything before creating or modifying the private database.
    for payload in payloads.values():
        validate(payload)
    PRIVATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = PRIVATE_DIR / "aa.sqlite"
    fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    with sqlite3.connect(path) as db:
        return ingest(db, payloads, permission_sha256,
                      datetime.now(timezone.utc).isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--permission-file", type=Path,
                        help="Private file containing actual written consent from the provider")
    parser.add_argument("--confirm-authorized-scope", action="store_true",
                        help="Confirm written consent covers the intended FARO use")
    args = parser.parse_args()
    try:
        counts = run_live(args.permission_file, args.confirm_authorized_scope)
    except (ImportFailure, OSError, sqlite3.Error) as exc:
        print(f"Import stopped: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"imported": counts, "storage": "private local database"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
