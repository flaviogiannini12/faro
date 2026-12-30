"""FARO v0.1 explainable prototype, consuming the existing brief JSON.

Never purchase or call a generative endpoint. Results are provisional where
commercial entitlement, exact benchmark settings or source coverage are unknown.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import math
import applications
import matching
import normalization as norm
from collector import Database, ROOT

VERSION="faro-recommender-0.1"
WEIGHTS={
    "quality":{"quality":.65,"cost":.25,"usage":.10},
    "cost":{"quality":.25,"cost":.65,"usage":.10},
    "balanced":{"quality":.45,"cost":.45,"usage":.10},
    "control":{"quality":.45,"cost":.45,"usage":.10},
}
TASKS={"image":{"text_to_image":"text_to_image","image_edit":"image_edit","image_to_image":"image_edit",
                "any_image":None},
       "video":{"text_to_video":"text_to_video","image_to_video":"image_to_video",
                "video_to_video":"video_edit","any_video":None}}
CONTROLS={"image":{"prompt","reference","precise","unknown"},
          "video":{"prompt","reference","motion","unknown"}}
NOTE_BUDGET="Indicative list price converted to EUR; Italian checkout, taxes, and charges not verified."
NOTE_PLAN="The application advertises this task; access to each specific model/task in this plan is not verified."
NOTE_PRICE="Conditional estimate from listed components; actual provider billing/minimums and request availability may differ."


def decimal_budget(value,level):
    if value=="unlimited":
        return None
    if value=="free" and level!="advanced":
        return Decimal(0)
    if isinstance(value,bool) or value is None:
        raise ValueError("Invalid budget")
    try:
        n=Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("Invalid budget") from error
    if not n.is_finite() or n<0 or (level=="advanced" and n<=0):
        raise ValueError("Invalid budget")
    return n


def validate_brief(raw):
    if not isinstance(raw,dict):
        raise ValueError("Brief must be an object")
    b=dict(raw)
    level=b.get("level"); media=b.get("format")
    if level not in ("basic","medium","advanced") or media not in TASKS or b.get("task") not in TASKS[media]:
        raise ValueError("Invalid level, format or task")
    if b.get("priority") not in WEIGHTS:
        raise ValueError("Invalid priority")
    budget_key="api_budget" if level=="advanced" else "monthly_budget"
    budget=decimal_budget(b.get(budget_key),level)
    if level!="basic":
        if b.get("control") not in CONTROLS[media]:
            raise ValueError("Invalid or missing control")
    if level=="medium" and b.get("volume") not in ("under20","20to100","over100","unknown"):
        raise ValueError("Invalid volume")
    if level=="advanced":
        field,values=("resolution",{"standard","high","unknown"}) if media=="image" else ("duration",{"short","medium","long","unknown"})
        if b.get(field) not in values:
            raise ValueError("Invalid or missing technical requirement")
    return b,budget


def budget_status(price,budget,kind="exact"):
    if price is None:
        return "unknown"
    if budget is not None and price>budget:
        return "out_of_budget"
    if kind!="exact":
        return "starting_price_only"
    return "within_list_budget" if budget is not None else "no_budget_limit"


def display_cost(value):
    return None if value is None else format(value.quantize(Decimal("0.0001")),"f")


def plan_from_row(row,fx,as_of,budget):
    name,minor,currency,kind,qty,unit,period,tax,day,url,note=row
    amt=Decimal(minor)/100
    converted=norm.eur(amt,currency,fx) if norm.fresh(day,as_of,"price") else None
    return {"plan":name,"original_amount":str(amt),"currency":currency,
            "eur_estimate":display_cost(converted),"price_kind":kind,
            "allowance":{"quantity":qty,"unit":unit,"period":period},
            "tax":tax,"date":day,"url":url,"note":note,
            "budget_status":budget_status(converted,budget,kind)},converted


def commercial_candidates(db,b,task,budget,fx,qmap,umap,as_of):
    items=[]
    rows=db.execute("""SELECT a.app_id,a.name,a.billing_group,a.website,a.evidence_url,a.observed_on
        FROM commercial_apps a JOIN commercial_app_tasks t USING(app_id)
        WHERE a.status='listed' AND t.task=?""",(task,)).fetchall()
    for app,name,group,website,evidence,day in rows:
        plans=[]
        for row in db.execute("""SELECT plan_name,price_minor,currency,price_kind,allowance_quantity,
            allowance_unit,allowance_period,tax,observed_on,evidence_url,note
            FROM commercial_current_plans WHERE billing_group=? ORDER BY price_minor,plan_name""",(group,)):
            p,cost=plan_from_row(row,fx,as_of,budget)
            plans.append((p,cost))
        eligible=[(p,c) for p,c in plans if p["budget_status"] in ("within_list_budget","no_budget_limit")]
        recurring=[(p,c) for p,c in eligible if p["allowance"]["period"]!="one_time"]
        # Trial credit doesn't get preferred over recurring access unless no
        # other known option exists, and is never presented as monthly renewal.
        monthly=[(p,c) for p,c in recurring if p["allowance"]["period"]=="month" and p["allowance"]["quantity"] is not None]
        pool=(monthly if b["level"]=="medium" and b["volume"]!="unknown" and monthly
              else recurring or eligible)
        chosen=min(pool,key=lambda x:(x[1],x[0]["plan"])) if pool else (None,None)
        plan,cost=chosen
        if plan is None and plans and all(p["budget_status"]=="out_of_budget" for p,_ in plans):
            continue
        model_evidence=[]
        for mid,label,url,offer_day in db.execute("""SELECT model_id,offered_label,evidence_url,observed_on
            FROM commercial_app_offers WHERE app_id=? AND match_status='documented_name'""",(app,)):
            if (mid,task) in qmap and norm.fresh(offer_day,as_of,"price"):
                model_evidence.append((mid,label,url,qmap[mid,task]))
        model_evidence.sort(key=lambda t:(-(t[3]["score"] if t[3]["score"] is not None else -1),t[1]))
        best=model_evidence[0] if model_evidence else None
        quality=best[3] if best else None
        # Popularity of the model on OpenRouter, never popularity of the app.
        adoption=umap.get((best[0],b["format"])) if best else None
        warnings=[NOTE_PLAN,NOTE_BUDGET]
        if plan and plan["allowance"]["period"]=="one_time":
            warnings.append("One-time free trial allowance, not a recurring monthly plan.")
        if b["level"]=="medium" and b["volume"]!="unknown":
            warnings.append("Monthly generation count cannot be verified: the plan's credits are not generation counts.")
            if monthly: warnings.append("Lowest priced observed plan with a documented monthly allowance; capacity not verified.")
        if b.get("control") not in (None,"prompt","unknown") or b["priority"]=="control":
            warnings.append("Specific control capability and plan entitlement unverified; no control score assigned.")
        if best:
            warnings.append("Quality refers to the best advertised named variant for this task, not quality or access of the selected plan.")
        else:
            warnings.append("No mapped advertised model with a current benchmark for this task.")
        if not norm.fresh(day,as_of,"price"):
            warnings.append("Application capability snapshot is stale.")
        if plan is None:
            warnings.append("No verified current list price within budget.")
        item={"id":app,"kind":"application","name":name,"website":website,
            "billing_group":group,"task":task,"app_source":evidence,"plan":plan,
            "other_observed_plans":[p for p,_ in plans if p!=plan],
            "price_eur":cost,"quality":quality,"usage":adoption,
            "quality_model":best[1] if best else None,"quality_model_source":best[2] if best else None,
            "control_status":"not_measured","entitlement_status":"unknown",
            "volume_status":"unknown" if b["level"]=="medium" else "not_requested",
            "warnings":warnings,
            "comparable":bool(plan and cost is not None and quality and quality["score"] is not None and
                              norm.fresh(day,as_of,"price") and plan["allowance"]["period"]!="one_time")}
        items.append(item)
    return items


def image_quote(rows,caps,b,task,single_provider=True):
    """Output-only or one input image scenario. Refuse unpriced token/MP usage.

    Default/1K list tariffs for standard images, explicit 2K capability and rate
    for high resolution. Unknown variants or unpriced references are not guessed.
    """
    control=b.get("control")
    if control in ("precise","reference"):
        return None,"Specific reference/control configuration not priced"
    if task not in ("text_to_image","image_edit"):
        return None,"No compatible image request scenario"
    params=caps.get("supported_parameters",{})
    refs=params.get("input_references",{})
    is_edit=task=="image_edit"
    if is_edit and not (isinstance(refs,dict) and (refs.get("max") or 0)>=1):
        return None,"Input-image capability not established"
    if not is_edit and (refs.get("min") or 0)>0:
        return None,"Endpoint requires an input image"
    high=b.get("resolution")=="high"
    res=[str(x).lower() for x in params.get("resolution",{}).get("values",[])]
    preferred="2k" if high else "1k"
    output=[r for r in rows if r["key"]=="output_image"]
    if not output or any(r["unit"]!="image" for r in output):
        return None,"Cost needs token/megapixel quantities or unrecognized units"
    exact=[r for r in output if str(r["variant"]).lower()==preferred]
    default=[r for r in output if r["variant"] is None]
    if exact:
        chosen=exact
    elif len(default)==1 and (not high or (preferred in res and len(output)==1 and single_provider)):
        chosen=default
    else:
        return None,"No unambiguous rate at requested resolution"
    if len(chosen)!=1:
        return None,"Ambiguous output rate"
    if high and not exact and (preferred not in res or not single_provider):
        return None,"2K capability not established"
    if is_edit and not any(r["key"]=="input_image" for r in rows):
        return None,"Input-image charge not explicitly documented for editing"
    total=Decimal(chosen[0]["usd"])
    billed=[chosen[0]]
    for r in rows:
        if r["key"]=="output_image":
            continue                       # mutually exclusive output tiers
        if r["key"]=="input_text":
            if Decimal(r["usd"])!=0:
                return None,"Prompt token quantity needed"
        elif r["key"] in ("input_image","input_reference","input_font"):
            if is_edit:
                if r["key"]!="input_image" or r["unit"]!="image" or r["variant"] is not None:
                    return None,"Input-reference billing not resolved"
                total+=Decimal(r["usd"]); billed.append(r)
            # no input image/reference/font in the text-only scenario
        else:
            return None,"Unknown additional billing component"
    return {"usd":total,"scenario":{"outputs":1,"resolution":preferred if (exact or (preferred in res and len(output)==1 and single_provider)) else "provider_default",
               "inputs":1 if is_edit else 0},"components":billed},None


def video_quote(rows,caps,b,task):
    if task!="text_to_video" or b.get("control") not in ("prompt","unknown"):
        return None,"Video input/reference/motion configuration not resolved"
    seconds={"short":5,"medium":8,"long":15,"unknown":5}[b["duration"]]
    if seconds not in (caps.get("supported_durations") or []):
        return None,"Model does not list the common scenario duration"
    if "720p" not in [str(x).lower() for x in caps.get("supported_resolutions") or []]:
        return None,"720p common scenario not corroborated"
    if set(caps.get("required_input_modalities") or [])-{"text"}:
        return None,"Endpoint requires additional input media"
    if caps.get("supported_tasks") and "generate" not in caps["supported_tasks"]:
        return None,"Generation task not listed"
    rates={r["key"]:r for r in rows}
    keys=("duration_seconds_without_audio_720p","duration_seconds_720p","cents_per_second_output_720p",
          "video_output_seconds_720p","cents_per_video_output_second_720p",
          "cents_per_second_output","duration_seconds")
    chosen=next((rates[k] for k in keys if k in rates),None)
    if not chosen:
        return None,"No compatible explicit per-second SKU (audio/token/quality-specific may require more inputs)"
    # Any other SKU must be a recognized alternative tier, a known unused input
    # or the explicit minimum. Unknown charges prevent a quote.
    recognized=("duration_seconds","cents_per_second_output","video_output_seconds",
                "cents_per_video_output_second","input_video_seconds","video_input_seconds",
                "cents_per_image_input","reference_images","cents_per_second_video_continuation")
    if any(not (k=="minimum_cents_per_generation" or k.startswith(recognized)) for k in rates):
        return None,"Unresolved extra billing SKU"
    total=Decimal(chosen["usd"])*seconds
    billed=[chosen]
    if "minimum_cents_per_generation" in rates:
        r=rates["minimum_cents_per_generation"]; total=max(total,Decimal(r["usd"])); billed.append(r)
    return {"usd":total,"scenario":{"seconds":seconds,"resolution":"720p","inputs":0,
            "audio":"no_audio" if "without_audio" in chosen["key"] else "not_specified_in_rate"},
            "components":billed},None


# Direct Runway documentation supports Muse image generation and Gen-4.5 /
# Gen-4 Turbo video. Do not infer direct provider capabilities from OpenRouter.
RUNWAY_MODEL_DOC="https://docs.dev.runwayml.com/guides/models/"
DIRECT_TASKS={
    "muse_image":{"text_to_image"},"muse_image_2":{"text_to_image"},
    "gen4.5":{"text_to_video"},"gen4_turbo":{"image_to_video"},
    "muse_video_2":{"text_to_video"},
}
def runway_quote(rows,caps,b,task,upstream):
    if task not in DIRECT_TASKS.get(upstream,set()) or b.get("control") not in ("prompt","unknown"):
        return None,"Direct provider scenario not validated"
    if len(rows)!=1:
        return None,"Ambiguous direct rate"
    r=rows[0]
    if task=="text_to_image" and r["unit"]=="output_image":
        if b["resolution"]=="high":
            return None,"2K capability on direct endpoint not corroborated"
        return {"usd":Decimal(r["usd"]),"scenario":{"outputs":1,"resolution":"provider_default","inputs":0},
                "components":[r]},None
    if r["unit"]!="output_second":
        return None,"Unknown direct rate unit"
    sec={"short":5,"medium":8,"long":15,"unknown":5}[b["duration"]]
    # Conservative common duration: direct list and model documentation
    # provide examples of 5s, not an assertion of every duration.
    if sec!=5:
        return None,"Direct duration not verified for this scenario"
    return {"usd":Decimal(r["usd"])*sec,"scenario":{"seconds":sec,"resolution":"720p",
            "inputs":1 if task=="image_to_video" else 0,"audio":"not_specified_in_rate"},
            "components":[r]},None


def api_candidates(db,b,task,budget,fx,qmap,umap,as_of):
    entries=db.execute("""SELECT s.source,m.source_model_id,m.upstream_id,m.upstream_name,m.capabilities_json,
        m.evidence_url,s.observed_at,l.model_id,l.method,c.provider,c.original_key,c.unit,c.variant,c.usd_per_unit
        FROM api_price_active a JOIN api_price_snapshots s ON s.snapshot_id=a.snapshot_id
        JOIN api_price_models m ON m.snapshot_id=s.snapshot_id
        JOIN api_price_components c ON c.snapshot_id=m.snapshot_id AND c.source_model_id=m.source_model_id
        LEFT JOIN comparison_model_links l ON l.source=s.source AND l.source_model_id=m.source_model_id
        WHERE m.category=? ORDER BY s.source,m.source_model_id,c.provider,c.component_no""",(b["format"],)).fetchall()
    groups=defaultdict(list)
    for row in entries:
        groups[row[:9]+(row[9],)].append(dict(key=row[10],unit=row[11],variant=row[12],usd=row[13]))
    result=[]
    provider_counts=defaultdict(set)
    for k in groups:
        provider_counts[k[0],k[1]].add(k[-1])
    for (source,sid,upstream,name,caps_json,url,day,mid,method,provider),rates in groups.items():
        caps=json.loads(caps_json)
        quality=qmap.get((mid,task)) if mid else None
        # A named mapping plus a benchmark in this exact task allows indicative
        # comparison; absence cannot prove an endpoint supports the task.
        if not quality:
            continue
        adoption=umap.get((mid,b["format"]))
        if source=="runway_price":
            quote,reason=runway_quote(rates,caps,b,task,upstream)
        elif b["format"]=="image":
            quote,reason=image_quote(rates,caps,b,task,len(provider_counts[source,sid])==1)
        else:
            quote,reason=video_quote(rates,caps,b,task)
        cost=norm.eur(quote["usd"],"USD",fx) if quote and norm.fresh(day,as_of,"price") else None
        status=budget_status(cost,budget)
        if status=="out_of_budget":
            continue
        warnings=[NOTE_PRICE,NOTE_BUDGET,"Named model association; identical benchmark checkpoint/settings not established."]
        if reason: warnings.append(reason)
        comparable_size=bool(quote and quote["scenario"].get("resolution")!="provider_default")
        if quote and not comparable_size:
            warnings.append("Default output size not established as the common scenario; price shown but not ranked.")
        if quote and cost is None: warnings.append("Stale list price or unavailable/stale currency reference.")
        if b.get("control") not in ("prompt","unknown") or b["priority"]=="control":
            warnings.append("Specific control requirement unverified; no control score assigned.")
        result.append({"id":source+":"+sid+":"+provider,"kind":"api_model","name":name,
            "model_id":mid,"upstream_id":upstream,"provider":provider,"source":source,
            "task":task,"price_source":url,"observed_at":day,"link_method":method,
            "price_eur":cost,"usd_estimate":str(quote["usd"]) if quote else None,
            "budget_status":status,"scenario":quote["scenario"] if quote else None,
            "billing_components":rates,"quality":quality,"usage":adoption,
            "control_status":"not_measured","warnings":warnings,
            "comparable":bool(cost is not None and quality["score"] is not None and comparable_size)})
    # One result per named variant AND exact scenario, not per provider. Keep
    # separate provider quotes; never average prices or geometries.
    buckets=defaultdict(list)
    no_quote=[]
    for item in result:
        if item["scenario"] is None or item["price_eur"] is None:
            no_quote.append(item); continue
        key=(item["model_id"],json.dumps(item["scenario"],sort_keys=True))
        buckets[key].append(item)
    unique=[]
    for items in buckets.values():
        items.sort(key=lambda i:(i["price_eur"],i["id"]))
        first=items[0]
        first["other_provider_quotes"]=[{k:i[k] for k in ("name","source","provider","upstream_id",
            "price_source","usd_estimate","budget_status","scenario")} |
            {"price_eur":display_cost(i["price_eur"])} for i in items[1:]]
        unique.append(first)
    return unique+no_quote


def rank_items(items,b,budget):
    weights=WEIGHTS[b["priority"]]
    comparable=[i for i in items if i["comparable"]]
    # Video audio specification is part of the scenario. Never rank an audio
    # variant together with an output whose audio status is not specified.
    # The current brief has no audio preference, so use the generic 720p cohort
    # and keep explicit no-audio quotes as separate conditional options.
    if b["level"]=="advanced" and b["format"]=="video":
        for i in comparable:
            if i["scenario"].get("audio")!="not_specified_in_rate":
                i["comparable"]=False
                i["warnings"].append("Different audio setting; separate estimate, not compared to generic output.")
        comparable=[i for i in items if i["comparable"]]
    if budget is None:
        price_scores=norm.percentiles({i["id"]:i["price_eur"] for i in comparable},higher=False)
    else:
        price_scores={i["id"]:norm.affordability(i["price_eur"],budget) for i in comparable}
    for i in items:
        scores={"quality":i["quality"]["score"] if i["quality"] else None,
                "cost":price_scores.get(i["id"]),
                "usage":i["usage"]["score"] if i["usage"] else None}
        i["score_components"]=scores
        i["score_interval"]=norm.score_interval(scores,weights)
        # No fabricated control requirement or certainty about entitlement.
        i["result_status"]="provisional_comparison" if i["comparable"] else "unranked_option"
        if b["priority"]=="control" or b.get("control") not in (None,"prompt","unknown"):
            i["result_status"]="control_not_verified"
        i["price_eur"]=display_cost(i["price_eur"])
    # Stable deterministic ordering of lower bounds; overlap is not dominance.
    ranked=[i for i in comparable if i["result_status"]=="provisional_comparison"]
    # Do not let a named model occupy multiple slots with provider variants.
    if b["level"]=="advanced":
        seen=set(); distinct=[]
        for i in sorted(ranked,key=lambda i:(-i["score_interval"]["lower"],-i["score_interval"]["coverage"],i["id"])):
            if i["model_id"] in seen:
                i["result_status"]="alternative_configuration"
                continue
            seen.add(i["model_id"]); distinct.append(i)
        ranked=distinct
    ranked.sort(key=lambda i:(-i["score_interval"]["lower"],-i["score_interval"]["coverage"],i["id"]))
    alternatives=[i for i in items if i not in ranked]
    alternatives.sort(key=lambda i:(i["price_eur"] is None,Decimal(i["price_eur"] or "0"),i["id"]))
    # Overlapping plausible score intervals cannot establish a definite winner.
    for i in ranked:
        lo=i["score_interval"]["lower"]
        i["ordering_uncertain"]=any(j is not i and j["score_interval"]["upper"]>=lo and
            i["score_interval"]["upper"]>=j["score_interval"]["lower"] for j in ranked)
    return ranked,alternatives


def project(item,level):
    if level!="basic":
        return item
    # Keep basic output free of scores and token/rate jargon.
    plan=item["plan"]
    return {"name":item["name"],"website":item["website"],"task":item["task"],
            "plan":plan["plan"] if plan else None,"monthly_price_eur_estimate":item["price_eur"],
            "original_price":(plan["original_amount"]+" "+plan["currency"]) if plan else None,
            "free":bool(plan and plan["original_amount"]=="0"),
            "one_time_trial":bool(plan and plan["allowance"]["period"]=="one_time"),
            "source":plan["url"] if plan else item["app_source"],
            "status":item["result_status"],
            "note":"List price; verify task access on the selected plan." if plan else "Current plan price not verified."}


def recommend(db,raw,as_of=None):
    as_of=as_of or date.today()
    b,budget=validate_brief(raw)
    applications.initialize(db)
    match_summary,_=matching.rebuild(db)
    qmap=norm.quality(db,as_of); umap=norm.usage_scores(db,as_of)
    fx=norm.fx_record(as_of,db=db)
    selected=TASKS[b["format"]][b["task"]]
    tasks=[selected] if selected else sorted(matching.MEDIA_TASKS[b["format"]])
    warnings=["Prototype: one quality source and one usage source; no final multi-source certification.",
        "Public named-variant match only; no verified identical checkpoint/settings.",
        "Weights, horizons and reference scenarios are proposed methodology, not validated user-study results.",
        "No definitive control score: the required independent control benchmark is not available."]
    if b["task"]=="image_to_image": warnings.append("Image-to-image approximated by image_edit benchmark; not a separate benchmark.")
    if b["task"]=="video_to_video": warnings.append("Video-to-video benchmark mapped to video_edit.")
    if not selected: warnings.append("Separate task lists; no pooling incomparable task scores.")
    if not fx["usable"]: warnings.append("Exchange rate reference stale/unavailable; non-zero USD costs excluded from priced ranking.")
    coverage={}
    for source,media,count,linked in db.execute("""SELECT s.source,m.category,COUNT(*),
          SUM(CASE WHEN l.model_id IS NULL THEN 0 ELSE 1 END)
          FROM api_price_active a JOIN api_price_snapshots s ON s.snapshot_id=a.snapshot_id
          JOIN api_price_models m ON m.snapshot_id=s.snapshot_id
          LEFT JOIN comparison_model_links l ON l.source=s.source AND l.source_model_id=m.source_model_id
          GROUP BY s.source,m.category"""):
        coverage[source+":"+media]={"source_identities":count,"named_links":linked}
    groups=[]
    for task in tasks:
        if b["level"]=="advanced":
            items=api_candidates(db,b,task,budget,fx,qmap,umap,as_of)
        else:
            items=commercial_candidates(db,b,task,budget,fx,qmap,umap,as_of)
        ranked,alts=rank_items(items,b,budget)
        groups.append({"task":task,"ranked_count":len(ranked),"alternative_count":len(alts),
            "recommendations":[project(i,b["level"]) for i in ranked],
            "alternatives":[project(i,b["level"]) for i in alts],
            "result_status":"provisional" if ranked else "insufficient_comparable_evidence"})
    return {"version":VERSION,"as_of":as_of.isoformat(),"brief":b,"currency_reference":fx,
        "weights":WEIGHTS[b["priority"]] if b["level"]!="basic" else None,
        "matching":match_summary,"catalog_coverage":coverage,"warnings":warnings,"groups":groups}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=ROOT/"data/faro.sqlite")
    parser.add_argument("--brief",type=Path,required=True)
    parser.add_argument("--as-of",type=date.fromisoformat,default=date.today())
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    db=Database(args.db)
    try:
        data=recommend(db,json.loads(args.brief.read_text(encoding="utf-8")),args.as_of)
        output=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(output+"\n",encoding="utf-8")
        else: print(output)
    finally:
        db.close()

if __name__=="__main__":
    main()
