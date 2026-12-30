"""Conservative association of current commercial observations to Arena variants.

Named-variant links are not checkpoint, benchmark-setting or plan-entitlement
confirmation. Keep them separate from catalog.confirm_mapping.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import catalog
import advanced
import usage
from collector import Database, ROOT, utcnow

MEDIA_TASKS = {"image": {"text_to_image", "image_edit"},
               "video": {"text_to_video", "image_to_video", "video_edit"}}
# Each translation is explicit, publisher scoped and tied to the exact visible
# labels in the 29 Dec 2026 snapshots. No fuzzy matching or suffix removal.
# Intentionally exclude e.g. Nano Banana 2 Web Search, GPT Image 2.6 Medium,
# Seedance 720p, Veo audio vs no audio, and dated revisions.
ALIASES = {
    ("google","Nano Banana 3"):("google","Gemini Nano Banana 3"),
    ("google","Nano Banana 2.1"):("google","Gemini Nano Banana 2.1"),
    ("google","Nano Banana 2 Lite (Gemini 3.1 Flash Lite Image)"):("google","Gemini 3.1 Flash-Lite Image (nano-banana-2-lite)"),
    ("openai","GPT Image 2.5 Flare"):("openai","GPT-Image-2.5 Flare"),
    ("openai","GPT Image 2.5 Sunburst"):("openai","GPT-Image-2.5 Sunburst"),
    ("runway","Gen-4.5"):("runway","Runway Gen-4.5"),
    ("black-forest-labs","FLUX.2 Flex"):("bfl","FLUX.2 [flex]"),
    ("black-forest-labs","FLUX.2 Klein 4B"):("bfl","FLUX.2 [klein] 4B"),
    ("black-forest-labs","FLUX.2 Max"):("bfl","FLUX.2 [max]"),
    ("black-forest-labs","FLUX.2 Pro"):("bfl","FLUX.2 [pro]"),
    ("black-forest-labs","FLUX 3 Video"):("bfl","FLUX 3 Video"),
    ("bytedance-seed","Seedream 4.5"):("bytedance","Seedream 4.5"),
    ("bytedance-seed","Seedream 5.0 Lite"):("bytedance","Seedream 5.0 Lite"),
    ("bytedance-seed","Seedream 5.0 Pro"):("bytedance","Seedream 5.0 Pro"),
    ("bytedance-seed","Seedream 5.5"):("bytedance","Seedream 5.5"),
    ("minimax","MiniMax H3 Image"):("minimax","MiniMax H3-Image"),
    ("x-ai","Grok Imagine Image 2.0"):("xai","Grok Imagine Image 2.0"),
    ("x-ai","Grok Imagine Video"):("xai","Grok Imagine Video"),
    ("x-ai","Grok Imagine Video 1.5"):("xai","Grok Imagine Video 1.5"),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS comparison_model_links (
  source TEXT NOT NULL, source_model_id TEXT NOT NULL, model_id TEXT NOT NULL REFERENCES catalog_models(model_id),
  media TEXT NOT NULL, method TEXT NOT NULL, scope TEXT NOT NULL,
  source_url TEXT NOT NULL, arena_url TEXT NOT NULL, checked_at TEXT NOT NULL,
  source_label TEXT NOT NULL, arena_label TEXT NOT NULL, note TEXT NOT NULL,
  PRIMARY KEY(source,source_model_id),
  FOREIGN KEY(source,source_model_id) REFERENCES catalog_source_models(source,source_model_id)
);
"""


def rebuild(db):
    advanced.initialize(db); usage.initialize(db); db.execute(SCHEMA)
    inputs=db.execute("""SELECT DISTINCT s.source,m.source_model_id,m.category,m.evidence_url
        FROM api_price_active a JOIN api_price_snapshots s ON s.snapshot_id=a.snapshot_id
        JOIN api_price_models m ON m.snapshot_id=s.snapshot_id
        UNION ALL
        SELECT DISTINCT s.source,o.source_model_id,s.category,s.source_url
        FROM usage_active a JOIN usage_snapshots s ON s.snapshot_id=a.snapshot_id
        JOIN usage_observations o ON o.snapshot_id=s.snapshot_id""").fetchall()
    # Only current overall benchmark evidence scoped to media; no special category
    # or historical-only record can establish the link.
    targets={}
    for mid,publisher,label,task,url in db.execute("""SELECT DISTINCT m.model_id,m.provider_id,m.model_name,o.task,o.source_url
        FROM catalog_models m JOIN catalog_arena_observations o ON o.model_id=m.model_id
        WHERE o.category='overall'""").fetchall():
        key=(publisher,catalog.label_key(label))
        targets.setdefault(key,[]).append((mid,label,task,url))
    at=utcnow()
    records=[]
    unresolved=[]
    try:
        for source,sid,media,url in sorted(inputs):
            row=db.execute("""SELECT provider_id,source_name,model_id,link_status FROM catalog_source_models
                              WHERE source=? AND source_model_id=?""",(source,sid)).fetchone()
            if not row or media not in MEDIA_TASKS:
                raise ValueError("Missing or invalid source identity")
            publisher,label,confirmed,status=row
            key=(publisher,catalog.label_key(label)); method="exact_publisher_label"
            if (publisher,label) in ALIASES:
                p,n=ALIASES[publisher,label]
                key=(p,catalog.label_key(n)); method="reviewed_alias"
            matches=[r for r in targets.get(key,[]) if r[2] in MEDIA_TASKS[media]]
            if confirmed:
                matches=[r for r in matches if r[0]==confirmed]
            if len({r[0] for r in matches})!=1:
                unresolved.append((source,sid,media,label,"No unique current same-media named variant"))
                continue
            mid,arena_label,_,arena_url=sorted(matches)[0]
            records.append((source,sid,mid,media,method,"named_variant_only",url,arena_url,at,
                            label,arena_label,"Public named model only; exact checkpoint and output settings not established."))
        db.execute("DELETE FROM comparison_model_links")
        db.many("INSERT INTO comparison_model_links VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",records)
        db.commit()
    except Exception:
        db.rollback(); raise
    return {"linked":len(records),"exact":sum(r[4]=="exact_publisher_label" for r in records),
            "aliases":sum(r[4]=="reviewed_alias" for r in records),"unresolved":len(unresolved)},unresolved


def export(db,out):
    out.parent.mkdir(parents=True,exist_ok=True)
    cur=db.execute("""SELECT source,source_model_id,source_label,arena_label,media,method,scope,
                      source_url,arena_url,checked_at,model_id,note
                      FROM comparison_model_links ORDER BY source,source_label,source_model_id""")
    with out.open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.writer(file); w.writerow([c[0] for c in cur.description]); w.writerows(cur)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=ROOT/"data/faro.sqlite")
    args=parser.parse_args()
    db=Database(args.db)
    try:
        summary,unresolved=rebuild(db)
        export(db,ROOT/"data/recommendation/matching.csv")
        with (ROOT/"data/recommendation/unresolved.csv").open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f); w.writerow(["source","source_model_id","media","label","reason"]); w.writerows(unresolved)
        print(summary)
    finally:
        db.close()

if __name__=="__main__":
    main()
