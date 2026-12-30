"""Comparable, dated evidence: no mixing Elo, requests, currencies or credits."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
import csv
import json
from pathlib import Path
from urllib.request import Request, urlopen
from collector import ROOT, utcnow

FX_SEED=ROOT/"seeds/fx_2026-12-29.json"
FX_URL="https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?lastNObservations=1&format=csvdata"
FX_SCHEMA="""CREATE TABLE IF NOT EXISTS fx_reference_rates (
    rate_date TEXT PRIMARY KEY, usd_per_eur TEXT NOT NULL, evidence_url TEXT NOT NULL, fetched_at TEXT NOT NULL
)"""
# Proposed research defaults, not statistical guarantees.
MAX_AGE={"quality":30,"usage":14,"price":30,"fx":5}


def fresh(value, as_of, metric):
    try:
        age=(as_of-date.fromisoformat(str(value)[:10])).days
        return 0<=age<=MAX_AGE[metric]
    except (ValueError,TypeError):
        return False


def percentiles(values, higher=True):
    """Empirical percentile (midrank ties) in a single homogeneous cohort."""
    if len(values)<2:
        return {key:None for key in values}
    ordered=sorted(values.items(),key=lambda kv:kv[1],reverse=not higher)
    out={}
    i=0
    while i<len(ordered):
        j=i+1
        while j<len(ordered) and ordered[j][1]==ordered[i][1]:
            j+=1
        value=100*((i+j-1)/2)/(len(ordered)-1)
        for key,_ in ordered[i:j]:
            out[key]=round(value,4)
        i=j
    return out


def quality(db,as_of):
    groups=defaultdict(list)
    for task,mid,name,rating,low,high,votes,rank,published,url,rev,license_name,license_url in db.execute("""
        SELECT task,model_id,model_name,rating,rating_lower,rating_upper,vote_count,rank,
               published_date,source_url,source_revision,license_name,license_url
        FROM catalog_arena_observations WHERE category='overall' AND model_id IS NOT NULL
        """).fetchall():
        if fresh(published,as_of,"quality"):
            groups[task,rev,published].append((mid,name,rating,low,high,votes,rank,url,license_name,license_url))
    result={}
    for (task,rev,day),xs in groups.items():
        scores=percentiles({r[0]:r[2] for r in xs})
        for mid,name,rating,low,high,votes,rank,url,license_name,license_url in xs:
            result[mid,task]={"score":scores[mid],"source":"Arena","model_name":name,
                "task":task,"raw_rating":rating,"rating_lower":low,"rating_upper":high,
                "votes":votes,"rank":rank,"cohort_size":len(xs),"date":day,"revision":rev,
                "url":url,"license":license_name,"license_url":license_url,"method":"within_task_snapshot_empirical_percentile"}
    return result


def usage_scores(db,as_of):
    # Rank is relative to the visible weekly top 10, not percentage market share.
    result={}
    rows=db.execute("""SELECT l.model_id,s.category,s.window_start,s.window_end,o.rank,
        o.displayed_count,o.approximate_count,s.source_url,s.license_name,s.snapshot_id
        FROM usage_active a JOIN usage_snapshots s ON s.snapshot_id=a.snapshot_id
        JOIN usage_observations o ON o.snapshot_id=s.snapshot_id
        JOIN comparison_model_links l ON l.source=s.source AND l.source_model_id=o.source_model_id""").fetchall()
    counts=dict(db.execute("SELECT snapshot_id,COUNT(*) FROM usage_observations GROUP BY snapshot_id").fetchall())
    for mid,media,start,end,rank,shown,approx,url,license,sid in rows:
        if not fresh(end,as_of,"usage"):
            continue
        n=counts[sid]
        if (mid,media) in result:
            raise ValueError("Multiple usage identities for same variant; aggregation not established")
        result[mid,media]={"score":round(100*(n-rank+1)/n,4),"source":"OpenRouter",
            "metric":"weekly_media_requests_visible_top_cohort","rank":rank,"cohort_size":n,
            "displayed_count":shown,"approximate_count":approx,"window_start":start,
            "window_end":end,"url":url,"license":license,"method":"visible_rank_not_market_share"}
    return result


def parse_fx_csv(raw,as_of):
    rows=list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    if len(rows)!=1:
        raise ValueError("Unexpected ECB single-observation response")
    row=rows[0]
    if row["KEY"]!="EXR.D.USD.EUR.SP00.A" or row["UNIT"]!="USD" or row["UNIT_MULT"]!="0":
        raise ValueError("Unexpected ECB series or units")
    day=date.fromisoformat(row["TIME_PERIOD"])
    amount=Decimal(row["OBS_VALUE"])
    if day>as_of or not amount.is_finite() or amount<=0:
        raise ValueError("Invalid or future ECB observation")
    return {"date":day.isoformat(),"rate":str(amount),"base":"EUR","quote":"USD",
            "source":"European Central Bank","url":FX_URL,
            "note":"Informational reference rate, not a payment or checkout rate."}


def refresh_fx(db,as_of=None):
    as_of=as_of or date.today()
    request=Request(FX_URL,headers={"User-Agent":"FARO-academic-collector/0.3","Accept":"text/csv"})
    with urlopen(request,timeout=20) as response:
        raw=response.read(32769)
    if len(raw)>32768:
        raise ValueError("ECB response too large")
    r=parse_fx_csv(raw,as_of)
    if not fresh(r["date"],as_of,"fx"):
        raise ValueError("ECB response is stale")
    db.execute(FX_SCHEMA)
    db.execute("""INSERT INTO fx_reference_rates VALUES (?,?,?,?)
               ON CONFLICT(rate_date) DO UPDATE SET usd_per_eur=excluded.usd_per_eur,
               evidence_url=excluded.evidence_url,fetched_at=excluded.fetched_at""",
               (r["date"],r["rate"],r["url"],utcnow()))
    db.commit()
    return r


def fx_record(as_of, path=FX_SEED, db=None):
    r=json.loads(Path(path).read_text(encoding="utf-8"))
    if db is not None:
        db.execute(FX_SCHEMA)
        row=db.execute("""SELECT rate_date,usd_per_eur,evidence_url FROM fx_reference_rates
                         WHERE rate_date<=? ORDER BY rate_date DESC LIMIT 1""",(as_of.isoformat(),)).fetchone()
        if row and row[0]>=r["date"]:
            r.update(date=row[0],rate=row[1],url=row[2])
    rate=Decimal(r["rate"])
    if (r["base"],r["quote"])!=("EUR","USD") or not rate.is_finite() or rate<=0:
        raise ValueError("Invalid FX reference")
    return dict(r,usable=fresh(r["date"],as_of,"fx"))


def eur(amount,currency,fx):
    amt=Decimal(str(amount))
    if not amt.is_finite() or amt<0:
        raise ValueError("Invalid cost")
    if currency=="EUR" or amt==0:
        return amt
    if currency=="USD" and fx["usable"]:
        return amt/Decimal(fx["rate"])
    return None


def affordability(price,budget):
    if price is None or budget is None:
        return None
    if budget==0:
        return 100.0 if price==0 else None
    if price>budget:
        return None
    return round(float(100*(1-price/budget)),4)


def score_interval(scores,weights):
    """Missing criterion gives an interval, not a fabricated zero observation.

    Fixed weights; don't renormalize each candidate with a different denominator.
    """
    if abs(sum(weights.values())-1)>1e-8:
        raise ValueError("Weights must sum to 1")
    if any(v is not None and not 0<=v<=100 for v in scores.values()):
        raise ValueError("Score outside domain")
    known=sum(weights[k] for k in weights if scores.get(k) is not None)
    lower=sum(weights[k]*scores[k] for k in weights if scores.get(k) is not None)
    return {"lower":round(lower,3),"upper":round(lower+(1-known)*100,3),
            "coverage":round(known,4),"point":round(lower,3) if abs(known-1)<1e-8 else None,
            "missing":[k for k in weights if scores.get(k) is None]}


def export_quality(db,out,as_of):
    rows=quality(db,as_of)
    out.parent.mkdir(parents=True,exist_ok=True)
    fields=["model_id","task","model_name","score","raw_rating","rating_lower","rating_upper","votes",
            "rank","cohort_size","source","date","revision","url","license","license_url","method"]
    with out.open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.DictWriter(file,fieldnames=fields); w.writeheader()
        for (mid,task),r in sorted(rows.items()):
            w.writerow(dict(model_id=mid,**r))
    return len(rows)
