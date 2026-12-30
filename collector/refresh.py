"""Daily local FARO collector. No generation, no unapproved scraping, no credentials."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import time
import uuid

import advanced
import applications
import collector
import usage
import matching
import normalization

SCHEMA = """
CREATE TABLE IF NOT EXISTS refresh_jobs (
    run_id TEXT NOT NULL, job TEXT NOT NULL, started_at TEXT NOT NULL,
    finished_at TEXT, status TEXT NOT NULL, detail TEXT NOT NULL,
    PRIMARY KEY(run_id,job)
);
"""
BLOCKED = {
    "openrouter_media_usage": "Media request rankings: public CC BY snapshot imported; no documented request-count API verified.",
    "replicate_usage": "Pending authorized API token, reuse rights and mapping of cumulative run counts.",
    "monthly_plans": "Official list snapshot retained; machine-readable access and reuse scope not verified.",
    "runway_price": "Dated direct price-list snapshot retained; automated list-price feed not verified.",
    "artificial_analysis": "Disabled until approved access and scope configured.",
    "design_arena": "Awaiting API credentials and source verification.",
}


@contextmanager
def lock(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    file=path.with_suffix(path.suffix+".refresh.lock")
    fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        os.write(fd,json.dumps({"pid":os.getpid(),"started":collector.utcnow()}).encode())
        yield
    finally:
        os.close(fd)
        file.unlink(missing_ok=True)


def initialize(db):
    db.execute(SCHEMA)
    advanced.initialize(db)
    usage.initialize(db)
    applications.initialize(db)
    db.commit()


def status(db):
    initialize(db)
    rows=[]
    for job in ("arena","openrouter_price","ecb_fx","matching",*BLOCKED):
        last=db.execute("""SELECT status,finished_at,detail FROM refresh_jobs
                         WHERE job=? ORDER BY started_at DESC LIMIT 1""",(job,)).fetchone()
        last_ok=db.execute("""SELECT finished_at FROM refresh_jobs
                            WHERE job=? AND status='ok' ORDER BY started_at DESC LIMIT 1""",(job,)).fetchone()
        age=None
        if last_ok and last_ok[0]:
            instant=datetime.fromisoformat(last_ok[0])
            age=round((datetime.now(timezone.utc)-instant).total_seconds()/3600,1)
        rows.append(dict(job=job,status=last[0] if last else ("blocked" if job in BLOCKED else "not_run"),
                         finished_at=last[1] if last else None,last_ok=last_ok[0] if last_ok else None,
                         stale=(age is None or age>36),detail=last[2] if last else BLOCKED.get(job,"Not run")))
    return rows


def run_once(db, selected=None, arena=collector.run, pricing=advanced.collect_openrouter,
             fx=normalization.refresh_fx):
    initialize(db)
    run_id=str(uuid.uuid4())
    jobs={
        "arena":lambda: {"arena_ingestion_id":arena(db)},
        "openrouter_price":lambda: advanced.ingest(db,"openrouter_price",pricing()),
        "ecb_fx":lambda: fx(db),
        "matching":lambda: matching.rebuild(db)[0],
    }
    selected=set(selected or jobs)
    if selected-set(jobs):
        raise ValueError("Unknown automatic job")
    result=[]
    def record_start(job):
        db.execute("INSERT INTO refresh_jobs VALUES (?,?,?,?,?,?)",
                   (run_id,job,collector.utcnow(),None,"running",""))
        db.commit()
    def finish(job, state, detail):
        db.execute("UPDATE refresh_jobs SET finished_at=?,status=?,detail=? WHERE run_id=? AND job=?",
                   (collector.utcnow(),state,detail,run_id,job))
        db.commit()
        value={"job":job,"status":state,"detail":detail}
        result.append(value)
        print(json.dumps(value,ensure_ascii=False),flush=True)
    for job,action in jobs.items():
        if job not in selected:
            continue
        record_start(job)
        try:
            finish(job,"ok",json.dumps(action(),ensure_ascii=False))
        except Exception as exc:
            db.rollback()
            # Error type only; do not dump endpoints, tokens or secrets.
            finish(job,"failed",type(exc).__name__+"; previous verified snapshot retained")
    for job,reason in BLOCKED.items():
        record_start(job)
        finish(job,"blocked",reason)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=collector.ROOT/"data/faro.sqlite")
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once",action="store_true")
    mode.add_argument("--watch",action="store_true")
    mode.add_argument("--status",action="store_true")
    mode.add_argument("--dry-run",action="store_true")
    parser.add_argument("--only",action="append",choices=["arena","openrouter_price","ecb_fx","matching"])
    args=parser.parse_args()
    if args.dry_run:
        print(json.dumps({"automatic":args.only or ["arena","openrouter_price","ecb_fx","matching"],
                          "blocked":BLOCKED,"interval_hours":24},indent=2))
        return 0
    if args.status:
        db=collector.Database(args.db)
        try:
            print(json.dumps(status(db),indent=2))
        finally:
            db.close()
        return 0
    try:
        with lock(args.db):
            while True:
                db=collector.Database(args.db)
                try:
                    result=run_once(db,args.only)
                    if any(row["status"]=="failed" for row in result):
                        code=1
                    else:
                        code=0
                finally:
                    db.close()
                if not args.watch:
                    return code
                time.sleep(24*60*60)
    except FileExistsError:
        print("Another refresh holds the DB lock. Verify no active run before removing a stale lock.",file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130

if __name__=="__main__":
    sys.exit(main())
