"""Public, read-only recommendation endpoint. Only answers the brief; no generation."""
from __future__ import annotations
from datetime import datetime
import gzip
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collector"))
from collector import Database
from recommendation import recommend, validate_brief

ALLOWED_ORIGINS = {"https://flaviogiannini12.github.io"}
KEYS = {"level", "format", "task", "priority", "monthly_budget", "api_budget", "volume", "control", "resolution", "duration"}
DATA = ROOT / "collector" / "data"
def db_available():
    return (DATA / "faro.sqlite.gz").is_file() or (DATA / "faro.sqlite").is_file()

def compute(brief):
    if not isinstance(brief, dict) or set(brief) - KEYS:
        raise ValueError("Invalid brief")
    if any(not isinstance(value, str) or len(value) > 40 for value in brief.values()):
        raise ValueError("Invalid brief values")
    validate_brief(brief)
    with tempfile.TemporaryDirectory(prefix="faro-") as directory:
        path = Path(directory) / "faro.sqlite"
        if (DATA / "faro.sqlite.gz").is_file():
            with gzip.open(DATA / "faro.sqlite.gz", "rb") as source, path.open("wb") as target:
                shutil.copyfileobj(source, target)
        elif (DATA / "faro.sqlite").is_file():
            with sqlite3.connect((DATA / "faro.sqlite").as_uri() + "?mode=ro", uri=True) as source, sqlite3.connect(path) as target:
                source.backup(target)
        else:
            raise RuntimeError("Database unavailable")
        db = Database(path)
        try:
            result = recommend(db, brief, datetime.now(ZoneInfo("Europe/Rome")).date())
        finally:
            db.close()
    manifest = DATA / "snapshot.json"
    result["data_snapshot"] = json.loads(manifest.read_text()) if manifest.is_file() else {"type": "sqlite", "created_on": None}
    return result

class handler(BaseHTTPRequestHandler):
    def headers_common(self):
        origin = self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
    def reply(self, status, value):
        body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.headers_common()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_OPTIONS(self):
        self.send_response(204)
        self.headers_common()
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
    def do_GET(self):
        self.reply(200 if db_available() else 503, {"status": "ok" if db_available() else "unavailable", "service": "FARO recommendations"})
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                self.reply(400, {"error": "Brief non valido."})
                return
            raw = json.loads(self.rfile.read(length))
            result = compute(raw)
        except (ValueError, UnicodeDecodeError, TypeError):
            self.reply(400, {"error": "Brief non valido. Rivedi le risposte."})
            return
        except Exception:
            self.reply(503, {"error": "I dati non sono disponibili in questo momento."})
            return
        self.reply(200, result)
