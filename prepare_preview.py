"""Stage the deployable frontend and server-only read-only database snapshot."""
import argparse
from datetime import datetime
import gzip
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parent
def prepare(out):
    out=Path(out).resolve()
    if out == ROOT or ROOT in out.parents:
        raise ValueError("Use a staging directory outside the source tree.")
    out.mkdir(parents=True,exist_ok=True)
    public=out/"public"
    public.mkdir(exist_ok=True)
    for name in ("index.html","style.css","app.js"):
        shutil.copy2(ROOT/name,public/name)
    for name in ("assets","brief","risultati"):
        shutil.copytree(ROOT/name,public/name,dirs_exist_ok=True)
    (out/"api").mkdir(exist_ok=True)
    shutil.copy2(ROOT/"api/recommend.py",out/"api/recommend.py")
    collector=out/"collector"
    collector.mkdir(exist_ok=True)
    for p in (ROOT/"collector").glob("*.py"):
        shutil.copy2(p,collector/p.name)
    shutil.copytree(ROOT/"collector/seeds",collector/"seeds",dirs_exist_ok=True)
    data=collector/"data"; data.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/"snapshot.sqlite"
        with sqlite3.connect((ROOT/"collector/data/faro.sqlite").as_uri()+"?mode=ro",uri=True) as source,sqlite3.connect(target) as copy:
            source.backup(copy)
        with target.open("rb") as source,gzip.open(data/"faro.sqlite.gz","wb",compresslevel=9) as dest:
            shutil.copyfileobj(source,dest)
    (data/"snapshot.json").write_text(json.dumps({"type":"sqlite_snapshot","created_on":datetime.now(ZoneInfo("Europe/Rome")).date().isoformat()}))
    (out/"vercel.json").write_text(json.dumps({"outputDirectory":"public","functions":{"api/recommend.py":{"includeFiles":"collector/**","maxDuration":30}}},indent=2))
    print(out)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("output");prepare(p.parse_args().output)
