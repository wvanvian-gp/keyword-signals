#!/usr/bin/env python3
"""Route the master keyword library into per-source run lists + gate assets.

The pilot showed the problem is routing, not content: long behavioral phrases
return nothing on Google Trends but are valuable on social/reviews, while short
searchable terms and emerging language work on Trends. This script reads the
tagged master library and emits:

  keywords/run_lists/trends_us.txt    — searchable terms for Google Trends (pytrends)
  keywords/run_lists/social_us.txt    — behavioral/discourse phrases (YouTube/Reddit/social)
  keywords/run_lists/reviews_us.txt   — product-findable seeds for retail review scraping
  keywords/run_lists/science.txt      — mechanism/IP terms (PubMed/patents)
  keywords/run_lists/regional.txt     — diffusion terms (excluded from US runs)
  keywords/baseline_suppression.json  — category baselines for the Novelty gate
  keywords/keyword_index.jsonl        — flat, gate-ready row per keyword with tags

Routing rules (per keyword):
  * reviews / science / regional channels -> their own list unchanged.
  * social_trends channel:
      - to TRENDS if the set is trends-routed (emerging language, regulatory,
        technology) OR the keyword is short (<= TREND_MAX_WORDS) and searchable,
        AND it is not a demoted head/baseline term.
      - to SOCIAL otherwise (long behavioral phrases).
  * head/baseline terms are demoted from TRENDS (kept for reviews/social) so the
    weak-signal Trends harvest is not flooded with mature category volume.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import yaml

HERE = Path(__file__).parent
REPO = HERE.parent
LIBRARY = HERE / "00_master_weak_signal_keywords.json"
RUN_DIR = HERE / "run_lists"
OVERNIGHT_CONFIG = REPO / "config" / "config.overnight.yaml"
AMAZON_CONFIG = REPO / "config" / "config.amazon.yaml"

TREND_MAX_WORDS = 3  # short social terms are searchable enough for Trends

# Mature category truths / head terms. On Trends these return high baseline
# volume (not weak signals), so they are demoted from the Trends harvest. They
# also seed the Novelty gate's suppression list. Kept for reviews/social.
BASELINE_TERMS = {
    "hydration", "moisturizer", "sunscreen", "sensitive skin", "skin barrier",
    "anti aging", "anti-aging", "wellness", "microbiome", "retinol",
    "niacinamide", "ceramide", "hyaluronic acid", "vitamin c", "spf",
    "fragrance free", "acne", "eczema", "dry skin", "oily skin",
    "dark spots", "hyperpigmentation", "collagen", "exfoliation",
    "cleanser", "toner", "serum", "eye cream", "face mask",
    "mineral sunscreen", "retinal serum", "ceramide moisturizer",
    "niacinamide serum", "vitamin c serum",
}


def _is_head_term(kw: str) -> bool:
    k = kw.lower().strip()
    if k in BASELINE_TERMS:
        return True
    # bare "<ingredient> serum/cream/moisturizer" 2-word head terms
    words = k.split()
    if len(words) == 2 and words[0] in {
        "ceramide", "niacinamide", "retinal", "retinol", "peptide", "collagen",
        "hyaluronic", "vitamin", "mineral", "panthenol",
    } and words[1] in {"serum", "cream", "moisturizer", "toner", "essence"}:
        return True
    return False


def load_rows(path: Path) -> List[Dict[str, Any]]:
    data = json.loads(path.read_text())["data"]
    rows: List[Dict[str, Any]] = []
    for category, sets in data.items():
        for s in sets:
            for kw in s["keywords"]:
                rows.append({
                    "keyword": kw,
                    "channel": s["channel"],
                    "category": category,
                    "set": s["name"],
                    "beiersdorf_category": s.get("beiersdorf_category"),
                    "novelty_trigger": s.get("novelty_trigger"),
                    "set_primary_source": s.get("primary_source"),
                    "signal_state": s.get("signal_state"),
                    "words": len(kw.split()),
                })
    return rows


def route(row: Dict[str, Any]) -> str:
    """Return the final routed primary_source for a keyword."""
    ch = row["channel"]
    if ch == "reviews":
        return "reviews"
    if ch == "science":
        return "science"
    if ch == "regional_diffusion":
        return "regional"
    # social_trends -> trends or social
    head = _is_head_term(row["keyword"])
    trends_routed_set = row["set_primary_source"] == "trends"
    short_searchable = row["words"] <= TREND_MAX_WORDS
    if (trends_routed_set or short_searchable) and not head:
        return "trends"
    return "social"


def _read_list(fname: str) -> List[str]:
    return [ln for ln in (RUN_DIR / fname).read_text().splitlines() if ln.strip()]


def write_overnight_config(file_map: Dict[str, str]) -> None:
    """Emit config/config.overnight.yaml with per-source routed keywords.

    Free pytrends backend (no paid Apify Trends). Keywords are routed so each
    source only receives terms it can actually resolve:
      google_trends <- trends_us (short searchable)
      youtube       <- social_us (behavioral discourse phrases)
      reviews       <- reviews_us (product-findable seeds)
    """
    config = {
        "run": {
            # run.keywords is the fallback; per-source lists below take priority
            "keywords": _read_list("trends_us.txt"),
            "geos": ["US"],
            "sources": ["google_trends", "youtube", "reviews"],
        },
        "sources": {
            "google_trends": {
                "backend": "pytrends",  # free; no paid Apify Trends
                "timeframe": "2023-01-01 2026-06-30",
                "resolve_topics": False,
                # rate-limit safety (see signals/sources/google_trends.py):
                "pace_seconds": 25,          # base gap between keywords
                "pace_max_seconds": 180,     # adaptive ceiling after throttling
                "max_block_strikes": 6,      # consecutive 429s -> stop cleanly (resumes next run)
                "block_cooldown_seconds": 60,  # exponential 429 backoff base
                "block_cooldown_max": 1800,
                "shuffle": True,             # randomize order so blocks don't starve the same tail
                "max_keywords_per_run": 0,   # 0 = all; set e.g. 60 to spread across days
                "state_path": "data/state/google_trends_progress.json",  # resume after a block
                "keywords": _read_list("trends_us.txt"),
            },
            "youtube": {
                "search_n": 3,
                "top_n": 5,
                "max_comments": 15,
                "include_transcripts": False,
                "query_formats": ["{kw}"],
                "keywords": _read_list("social_us.txt"),
            },
            "reviews": {
                "token": "${APIFY_TOKEN}",
                "pace_seconds": 2,
                "max_usd_per_retailer": 20.0,
                "max_usd": 60.0,  # 3 retailers x $20 hard ceiling
                "retailers": {
                    # max_products deepened to 12 (vs SERP top-5) to use the $20 cap;
                    # budget stays the hard safety net. iherb reviews matched to 100.
                    "sephora": {"options": {"max_products": 12, "discover_country": "us"}},
                    "ulta": {"options": {"max_products": 12, "discover_country": "us"}},
                    "iherb": {"options": {"max_products": 12, "max_reviews": 100, "country": "US"}},
                },
                "keywords": _read_list("reviews_us.txt"),
            },
        },
        "sink": {"type": "local_parquet", "local_parquet": {"dir": "data/out"}},
    }
    header = (
        "# AUTO-GENERATED by keywords/export_run_lists.py — do not edit by hand.\n"
        "# Overnight run, US only, FREE pytrends backend (no paid Apify Trends).\n"
        "# Keywords are ROUTED per source: Trends gets short searchable terms,\n"
        "# YouTube gets behavioral discourse phrases, reviews gets product seeds.\n"
        "# science/regional lists are intentionally NOT run in a US overnight pass.\n\n"
    )
    OVERNIGHT_CONFIG.write_text(
        header + yaml.safe_dump(config, sort_keys=False, width=100, allow_unicode=True)
    )


def write_amazon_config() -> None:
    """Emit config/config.amazon.yaml — Amazon run kept SEPARATE from the overnight
    pipeline, using the same review seed keywords so we can validate that they
    resolve to real SKUs. Amazon is a 2-hop actor (crawler -> reviews scraper).
    """
    review_kws = _read_list("reviews_us.txt")
    config = {
        "run": {
            "keywords": review_kws,
            "geos": ["US"],
            "sources": ["reviews"],
        },
        "sources": {
            "reviews": {
                "token": "${APIFY_TOKEN}",
                "pace_seconds": 2,
                "max_usd_per_retailer": 20.0,
                "max_usd": 20.0,
                "retailers": {
                    "amazon": {"options": {"domain": "com", "max_products": 12, "max_reviews": 100}},
                },
                "keywords": review_kws,
            },
        },
        "sink": {"type": "local_parquet", "local_parquet": {"dir": "data/out"}},
    }
    header = (
        "# AUTO-GENERATED by keywords/export_run_lists.py — do not edit by hand.\n"
        "# SEPARATE Amazon-only run (NOT part of config.overnight.yaml).\n"
        "# Same review seed keywords as the overnight reviews list, US only.\n"
        "# Amazon = junglee/amazon-crawler -> junglee/amazon-reviews-scraper (2-hop).\n\n"
    )
    AMAZON_CONFIG.write_text(
        header + yaml.safe_dump(config, sort_keys=False, width=100, allow_unicode=True)
    )


def main() -> None:
    rows = load_rows(LIBRARY)
    for r in rows:
        r["primary_source"] = route(r)
        r["is_head_term"] = _is_head_term(r["keyword"])

    RUN_DIR.mkdir(exist_ok=True)
    buckets: Dict[str, List[str]] = {"trends": [], "social": [], "reviews": [],
                                     "science": [], "regional": []}
    for r in rows:
        buckets[r["primary_source"]].append(r["keyword"])

    # de-dup preserving order per bucket
    file_map = {
        "trends": "trends_us.txt",
        "social": "social_us.txt",
        "reviews": "reviews_us.txt",
        "science": "science.txt",
        "regional": "regional.txt",
    }
    for src, fname in file_map.items():
        seen: set = set()
        uniq = [k for k in buckets[src] if not (k.lower() in seen or seen.add(k.lower()))]
        (RUN_DIR / fname).write_text("\n".join(uniq) + "\n")

    # baseline suppression list for the Novelty gate
    baseline = sorted(BASELINE_TERMS | {
        r["keyword"] for r in rows if r["is_head_term"]
    })
    (HERE / "baseline_suppression.json").write_text(
        json.dumps({
            "purpose": "Category baselines to SUPPRESS unless a novelty trigger is present "
                       "(Workflow-1 Novelty/Weakness gate).",
            "terms": baseline,
        }, indent=2) + "\n"
    )

    # flat, gate-ready index
    with (HERE / "keyword_index.jsonl").open("w") as f:
        for r in rows:
            f.write(json.dumps({
                "keyword": r["keyword"],
                "primary_source": r["primary_source"],
                "channel": r["channel"],
                "beiersdorf_category": r["beiersdorf_category"],
                "novelty_trigger": r["novelty_trigger"],
                "signal_state": r["signal_state"],
                "category": r["category"],
                "words": r["words"],
                "is_head_term": r["is_head_term"],
            }) + "\n")

    write_overnight_config(file_map)
    write_amazon_config()

    # consolidated, human-readable keyword list (grouped by source + flat with tags)
    by_source: Dict[str, List[str]] = {}
    for src in file_map:
        by_source[src] = _read_list(file_map[src])
    keywords_list = {
        "project": "Beiersdorf weak-signal keyword library",
        "total_keywords": len(rows),
        "categories": len({r["category"] for r in rows}),
        "primary_source_counts": {s: len(v) for s, v in by_source.items()},
        "by_primary_source": by_source,
        "keywords": [
            {
                "keyword": r["keyword"],
                "primary_source": r["primary_source"],
                "category": r["category"],
                "beiersdorf_category": r["beiersdorf_category"],
                "novelty_trigger": r["novelty_trigger"],
                "signal_state": r["signal_state"],
                "words": r["words"],
            }
            for r in rows
        ],
    }
    (HERE / "keywords_list.json").write_text(json.dumps(keywords_list, indent=2) + "\n")

    # report
    print("routed keyword counts:")
    for src, fname in file_map.items():
        n = len((RUN_DIR / fname).read_text().strip().splitlines())
        print(f"  {src:9} {n:4}  -> run_lists/{fname}")
    print(f"baseline suppression terms: {len(baseline)} -> baseline_suppression.json")
    print(f"flat index rows: {len(rows)} -> keyword_index.jsonl")
    print(f"overnight config -> {OVERNIGHT_CONFIG.relative_to(REPO)}")
    print(f"amazon config    -> {AMAZON_CONFIG.relative_to(REPO)}")
    print(f"keywords list    -> keywords/keywords_list.json")


if __name__ == "__main__":
    main()
