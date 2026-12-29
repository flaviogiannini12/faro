"""FARO canonical catalog: common identity layer, with auditable source links.

A canonical record is an observed model/variant, not a claim of commercial
availability. Source scores remain in their original snapshot tables.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import unicodedata
import uuid

ROOT = Path(__file__).resolve().parent
NAMESPACE = uuid.UUID("cc5569b0-e5aa-4ac7-a569-ff5d83d96d17")
SOURCES = {
    "arena": ("Arena", "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset"),
    "artificial_analysis": ("Artificial Analysis", "https://artificialanalysis.ai/"),
    "design_arena": ("Design Arena", "https://designarena.ai/"),
}
# Normalize only known publisher aliases; never use fuzzy company matching.
PROVIDER_NAMES = {
    "google": "Google", "alibaba": "Alibaba", "bytedance": "ByteDance",
    "bfl": "Black Forest Labs", "openai": "OpenAI", "xai": "xAI",
    "kling": "Kling", "recraft": "Recraft", "reve": "Reve",
    "luma-ai": "Luma AI", "minimax": "MiniMax", "ideogram": "Ideogram",
    "microsoft-ai": "Microsoft AI", "krea": "Krea", "meta": "Meta",
    "runway": "Runway", "pruna": "Pruna AI", "shengshu": "ShengShu",
    "tencent": "Tencent", "hidream": "HiDream", "kandinsky": "Kandinsky",
    "nvidia": "NVIDIA", "stability-ai": "Stability AI", "aorizon": "Aorizon",
    "genmo": "Genmo", "leonardo-ai": "Leonardo AI", "lightricks": "Lightricks",
    "pika": "Pika", "pixverse": "PixVerse", "skyreel": "SkyReels",
    "stepfun": "StepFun", "zai": "Z.ai",
}
PROVIDER_ALIASES = {
    **{key: key for key in PROVIDER_NAMES},
    **{value.casefold(): key for key, value in PROVIDER_NAMES.items()},
    "microsoft": "microsoft-ai", "black forest labs": "bfl",
    "stability ai": "stability-ai", "luma ai": "luma-ai",
    "leonardo ai": "leonardo-ai", "z.ai": "zai",
}
# These are proposed correspondences only (not confirmed aliases).
# Preserve revision, precision, resolution, quality and audio settings.
ARENA_ALIAS_CANDIDATES = {
    ("stability-ai", "stable-diffusion-v35-large"): "Stable Diffusion 3.5 Large",
    ("bfl", "flux-1-dev-fp8"): "FLUX.1 [dev] (FP8)",
    ("bfl", "flux-1.1-pro"): "FLUX1.1 [pro]",
    ("google", "imagen-3.0-generate-002"): "Imagen 3 (generate-002)",
    ("ideogram", "ideogram-v2"): "Ideogram 2.0",
    ("luma-ai", "photon"): "Luma Photon",
    ("openai", "dall-e-3"): "DALL-E 3",
    ("recraft", "recraft-v3"): "Recraft V3",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_sources (
  source TEXT PRIMARY KEY, label TEXT NOT NULL, attribution_url TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog_providers (
  provider_id TEXT PRIMARY KEY, name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog_models (
  model_id TEXT PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES catalog_providers(provider_id),
  model_name TEXT NOT NULL, label_key TEXT NOT NULL,
  created_at TEXT NOT NULL, UNIQUE(provider_id,label_key)
);
CREATE TABLE IF NOT EXISTS catalog_source_models (
  source TEXT NOT NULL REFERENCES catalog_sources(source),
  source_model_id TEXT NOT NULL, source_provider TEXT NOT NULL,
  source_name TEXT NOT NULL,
  provider_id TEXT NOT NULL REFERENCES catalog_providers(provider_id),
  model_id TEXT REFERENCES catalog_models(model_id),
  link_status TEXT NOT NULL CHECK(link_status IN ('anchor','confirmed','unresolved')),
  evidence TEXT, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
  PRIMARY KEY(source,source_model_id),
  CHECK((link_status='unresolved' AND model_id IS NULL) OR
        (link_status IN ('anchor','confirmed') AND model_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS catalog_candidates (
  source TEXT NOT NULL, source_model_id TEXT NOT NULL,
  model_id TEXT NOT NULL REFERENCES catalog_models(model_id),
  reason TEXT NOT NULL,
  PRIMARY KEY(source,source_model_id,model_id),
  FOREIGN KEY(source,source_model_id) REFERENCES catalog_source_models(source,source_model_id)
);
CREATE INDEX IF NOT EXISTS catalog_source_model_idx ON catalog_source_models(model_id);
CREATE INDEX IF NOT EXISTS catalog_model_provider_idx ON catalog_models(provider_id);
"""
VIEWS = {
    "catalog_arena_observations": """
        SELECT o.*, s.source, s.task, s.source_url, s.license_name, s.license_url,
               s.source_revision, s.fetched_at, m.model_id, m.link_status
        FROM active_snapshots a JOIN snapshots s ON s.snapshot_id=a.snapshot_id
        JOIN observations o ON o.snapshot_id=s.snapshot_id
        LEFT JOIN catalog_source_models m ON m.source=s.source AND m.source_model_id=o.source_model_id
        WHERE s.source='arena'
    """,
    "catalog_arena_current_models": """
        SELECT DISTINCT m.model_id, m.provider_id, m.model_name
        FROM catalog_models m JOIN catalog_arena_observations o ON o.model_id=m.model_id
        WHERE o.category='overall'
    """,
    "catalog_arena_capabilities": """
        SELECT DISTINCT model_id, task FROM catalog_arena_observations
        WHERE category='overall' AND model_id IS NOT NULL
    """,
}

def now():
    return datetime.now(timezone.utc).isoformat()


def label_key(name):
    """Case and Unicode normalization only; do not strip variant qualifiers."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Empty catalog label")
    return " ".join(unicodedata.normalize("NFC", name).split()).casefold()


def provider_key(raw):
    normalized = label_key(raw)
    # Unknown provider labels remain distinct; no punctuation stripping.
    return PROVIDER_ALIASES.get(normalized, normalized)


def stable_id(provider, name):
    return str(uuid.uuid5(NAMESPACE, json.dumps([provider, label_key(name)],
                                                ensure_ascii=False, separators=(",", ":"))))


def initialize(db):
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)
    for name, query in VIEWS.items():
        prefix = "CREATE OR REPLACE VIEW" if db.pg else "CREATE VIEW IF NOT EXISTS"
        db.execute(f"{prefix} {name} AS {query}")
    for source, (label, url) in SOURCES.items():
        db.execute("""INSERT INTO catalog_sources VALUES (?,?,?)
                      ON CONFLICT(source) DO NOTHING""", (source, label, url))


def register_provider(db, raw):
    key = provider_key(raw)
    db.execute("""INSERT INTO catalog_providers VALUES (?,?)
                  ON CONFLICT(provider_id) DO NOTHING""", (key, PROVIDER_NAMES.get(key, raw)))
    return key


def register_source_model(db, source, source_model_id, source_provider, source_name, *,
                          anchor=False, at=None):
    """Create an identity. Only Arena overall records may auto-anchor.

    New external identities are unresolved, even if labels match exactly.
    Their benchmark/setting compatibility is not inferred by name.
    """
    if not isinstance(source_model_id, str) or not source_model_id.strip():
        raise ValueError("Missing source model ID")
    if anchor and source != "arena":
        raise ValueError("Only Arena overall records can seed canonical models")
    if not db.execute("SELECT 1 FROM catalog_sources WHERE source=?", (source,)).fetchone():
        raise ValueError("Unknown source; register attribution before importing identities")
    timestamp = at or now()
    provider = register_provider(db, source_provider)
    key = label_key(source_name)
    old = db.execute("""SELECT source_provider,source_name,provider_id,model_id,link_status
                         FROM catalog_source_models WHERE source=? AND source_model_id=?""",
                     (source, source_model_id)).fetchone()
    if old:
        # Keep the original label and mapping. A provider/variant change on a stable
        # upstream ID requires explicit reconciliation, not a silent relabeling.
        if old[2] != provider or label_key(old[1]) != key:
            raise ValueError("Source identity metadata changed; catalog reconciliation required")
        db.execute("""UPDATE catalog_source_models SET last_seen_at=?
                      WHERE source=? AND source_model_id=?""", (timestamp, source, source_model_id))
        if old[3] is not None or not anchor:
            return old[3]
    if anchor:
        model_id = stable_id(provider, source_name)
        db.execute("""INSERT INTO catalog_models VALUES (?,?,?,?,?)
                      ON CONFLICT(provider_id,label_key) DO NOTHING""",
                   (model_id, provider, source_name, key, timestamp))
        model_id = db.execute("""SELECT model_id FROM catalog_models WHERE provider_id=?
                                 AND label_key=?""", (provider, key)).fetchone()[0]
        if old:
            db.execute("""UPDATE catalog_source_models SET model_id=?, link_status='anchor',
                          evidence=? WHERE source=? AND source_model_id=?""",
                       (model_id, "Arena overall observation; exact provider and label", source, source_model_id))
            db.execute("DELETE FROM catalog_candidates WHERE source=? AND source_model_id=?", (source, source_model_id))
        else:
            db.execute("""INSERT INTO catalog_source_models VALUES (?,?,?,?,?,?,?,?,?,?)""",
                       (source, source_model_id, source_provider, source_name, provider, model_id,
                        "anchor", "Arena overall observation; exact provider and label", timestamp, timestamp))
        return model_id
    if not old:
        db.execute("""INSERT INTO catalog_source_models VALUES (?,?,?,?,?,?,?,?,?,?)""",
                   (source, source_model_id, source_provider, source_name, provider, None,
                    "unresolved", None, timestamp, timestamp))
    return None


def refresh_candidates(db):
    """Rebuild suggestions for unmatched identities; never auto-approve aliases."""
    db.execute("DELETE FROM catalog_candidates")
    identities = db.execute("""SELECT source,source_model_id,provider_id,source_name
                              FROM catalog_source_models WHERE link_status='unresolved'""").fetchall()
    for source, sid, provider, name in identities:
        suggestions = [(label_key(name), "Exact normalized label; variant equivalence unverified")]
        alias = ARENA_ALIAS_CANDIDATES.get((provider, label_key(name))) if source == "arena" else None
        if alias:
            suggestions.append((label_key(alias), "Arena label/slug correspondence; unverified"))
        for key, why in suggestions:
            target = db.execute("""SELECT model_id FROM catalog_models WHERE provider_id=?
                                   AND label_key=?""", (provider, key)).fetchone()
            if target:
                db.execute("""INSERT INTO catalog_candidates VALUES (?,?,?,?)
                              ON CONFLICT(source,source_model_id,model_id) DO NOTHING""",
                           (source, sid, target[0], why))


def confirm_mapping(db, source, source_model_id, model_id, evidence):
    """Explicitly attach a source identity to a canonical variant with evidence.

    The caller must verify equivalence, including settings/checkpoint when
    relevant. This does not imply equal benchmark methodology or data rights.
    """
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("Mapping requires evidence")
    row = db.execute("""SELECT provider_id,model_id FROM catalog_source_models
                        WHERE source=? AND source_model_id=?""", (source, source_model_id)).fetchone()
    target = db.execute("SELECT provider_id FROM catalog_models WHERE model_id=?", (model_id,)).fetchone()
    if not row or not target or row[0] != target[0]:
        raise ValueError("Unknown identity or provider mismatch")
    if row[1] and row[1] != model_id:
        raise ValueError("Refusing to overwrite an existing mapping")
    if not row[1]:
        db.execute("""UPDATE catalog_source_models SET model_id=?,link_status='confirmed',evidence=?
                      WHERE source=? AND source_model_id=?""",
                   (model_id, evidence, source, source_model_id))
    db.execute("DELETE FROM catalog_candidates WHERE source=? AND source_model_id=?", (source, source_model_id))



def register_new_variant(db, source, source_model_id, evidence):
    """Promote a validated identity not represented in the existing catalog.

    Requires reviewed evidence. Exact-label collisions must instead be resolved
    with confirm_mapping; no external source is an automatic source of truth.
    """
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("New variant requires evidence")
    row = db.execute("""SELECT provider_id,source_name,model_id FROM catalog_source_models
                        WHERE source=? AND source_model_id=?""", (source, source_model_id)).fetchone()
    if not row:
        raise ValueError("Unknown source identity")
    provider, name, existing = row
    if existing is not None:
        return existing
    key = label_key(name)
    if db.execute("SELECT 1 FROM catalog_models WHERE provider_id=? AND label_key=?",
                  (provider, key)).fetchone():
        raise ValueError("Existing exact label; verify and confirm the mapping instead")
    model_id = stable_id(provider, name)
    db.execute("INSERT INTO catalog_models VALUES (?,?,?,?,?)",
               (model_id, provider, name, key, now()))
    confirm_mapping(db, source, source_model_id, model_id, evidence)
    return model_id


def sync_arena(db):
    """Sync the active Arena identities in the same transaction as ingestion.

    Overall records first; older/specialized-only labels stay unresolved.
    Historical records and original scores are never rewritten.
    """
    rows = db.execute("""SELECT o.source_model_id,o.organization,o.model_name,
                         MAX(CASE WHEN o.category='overall' THEN 1 ELSE 0 END)
                         FROM active_snapshots a JOIN observations o ON o.snapshot_id=a.snapshot_id
                         WHERE a.source='arena'
                         GROUP BY o.source_model_id,o.organization,o.model_name
                         ORDER BY 4 DESC,1""").fetchall()
    timestamp = now()
    for sid, org, name, overall in rows:
        register_source_model(db, "arena", sid, org, name, anchor=bool(overall), at=timestamp)
    refresh_candidates(db)


def summary(db):
    queries = {
        "canonical_models": "SELECT COUNT(*) FROM catalog_models",
        "current_arena_models": "SELECT COUNT(*) FROM catalog_arena_current_models",
        "current_arena_providers": "SELECT COUNT(DISTINCT provider_id) FROM catalog_arena_current_models",
        "source_identities": "SELECT COUNT(*) FROM catalog_source_models",
        "unresolved_identities": "SELECT COUNT(*) FROM catalog_source_models WHERE link_status='unresolved'",
        "suggested_links": "SELECT COUNT(*) FROM catalog_candidates",
        "active_arena_observations": "SELECT COUNT(*) FROM catalog_arena_observations",
        "active_arena_observations_linked": "SELECT COUNT(*) FROM catalog_arena_observations WHERE model_id IS NOT NULL",
    }
    result = {key: db.execute(query).fetchone()[0] for key, query in queries.items()}
    result["identities_by_source"] = dict(db.execute("""SELECT source,COUNT(*) FROM catalog_source_models GROUP BY source""").fetchall())
    result["current_models_by_task"] = dict(db.execute("""SELECT task,COUNT(*) FROM catalog_arena_capabilities GROUP BY task""").fetchall())
    return result


def export_catalog(db, output):
    output.mkdir(parents=True, exist_ok=True)
    # Export Arena-derived data only; other source terms may restrict identity
    # redistribution. Never expose the private Artificial Analysis DB.
    statements = {
        "catalog_models.csv": """SELECT m.model_id,p.name AS provider,m.model_name,m.created_at,
                                  s.source AS source,s.attribution_url
                                  FROM catalog_arena_current_models c
                                  JOIN catalog_models m ON m.model_id=c.model_id
                                  JOIN catalog_providers p ON p.provider_id=m.provider_id
                                  JOIN catalog_sources s ON s.source='arena'
                                  ORDER BY p.name,m.model_name""",
        "catalog_capabilities.csv": "SELECT * FROM catalog_arena_capabilities ORDER BY model_id,task",
        "catalog_arena_identities.csv": """SELECT source,source_model_id,source_provider,source_name,
                                          model_id,link_status,evidence
                                          FROM catalog_source_models WHERE source='arena'
                                          ORDER BY source_provider,source_name""",
        "catalog_arena_candidates.csv": """SELECT i.source,i.source_model_id,i.source_name,
                                             m.model_id,m.model_name,c.reason
                                             FROM catalog_candidates c JOIN catalog_source_models i
                                             ON i.source=c.source AND i.source_model_id=c.source_model_id
                                             JOIN catalog_models m ON m.model_id=c.model_id
                                             WHERE i.source='arena' ORDER BY i.source_name""",
    }
    for name, statement in statements.items():
        cursor = db.execute(statement)
        with (output / name).open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow([c[0] for c in cursor.description])
            writer.writerows(cursor.fetchall())
    (output / "ATTRIBUTION.txt").write_text(
        "Arena Leaderboard Dataset — https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset\n"
        "CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/\n"
        "FARO derived identity catalog; no endorsement. Alias candidates are unverified.\n",
        encoding="utf-8",
    )


def main():
    from collector import Database
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "faro.sqlite")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "catalog")
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("Existing Arena database required; run collector.py first")
    db = Database(args.db)
    try:
        sync_arena(db)
        db.commit()
        export_catalog(db, args.output)
        print(json.dumps(summary(db), indent=2, ensure_ascii=False))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
