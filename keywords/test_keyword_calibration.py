#!/usr/bin/env python3
"""Calibrate keyword library against Google Trends (US).

Usage:
  .venv/bin/python keywords/test_keyword_calibration.py --dry-run
  .venv/bin/python keywords/test_keyword_calibration.py --sample 200 --pace 6
  .venv/bin/python keywords/test_keyword_calibration.py --all --pace 6

Writes:
  keywords/calibration_report.json       — summary + stats
  keywords/calibration_probes.jsonl      — one JSON line per keyword probed
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

LIBRARY = Path(__file__).with_name("00_master_weak_signal_keywords.json")
REPORT = Path(__file__).with_name("calibration_report.json")
PROBES = Path(__file__).with_name("calibration_probes.jsonl")

_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


def load_keywords(path: Path) -> List[Dict[str, Any]]:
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
                    "words": len(kw.split()),
                })
    return rows


def sample_rows(rows: List[Dict[str, Any]], n: int, seed: int) -> List[Dict[str, Any]]:
    """Stratified sample: proportional per channel, at least 1 per channel."""
    by_ch: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_ch[r["channel"]].append(r)
    rng = random.Random(seed)
    picked: List[Dict[str, Any]] = []
    for ch in sorted(by_ch.keys()):
        picked.append(rng.choice(by_ch[ch]))
    remaining = max(0, n - len(picked))
    pool = [r for r in rows if r not in picked]
    if remaining and pool:
        picked.extend(rng.sample(pool, min(remaining, len(pool))))
    return picked


def _make_client():
    from pytrends.request import TrendReq
    return TrendReq(
        hl="en-US", tz=0, timeout=(10, 45), retries=2,
        backoff_factor=2.0, requests_args={"headers": _UA},
    )


def trends_probe(
    client,
    keyword: str,
    geo: str = "US",
    timeframe: str = "today 12-m",
    retries: int = 3,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "keyword": keyword, "geo": geo, "hit": False,
        "max_interest": 0, "mean_interest": 0.0, "months": 0, "error": None,
    }
    for attempt in range(retries):
        try:
            client.build_payload([keyword], timeframe=timeframe, geo=geo)
            df = client.interest_over_time()
            if df is None or df.empty:
                return out
            col = keyword if keyword in df.columns else df.columns[0]
            series = df[col].astype(int)
            out["months"] = int(len(series))
            out["max_interest"] = int(series.max())
            out["mean_interest"] = round(float(series.mean()), 2)
            out["hit"] = out["max_interest"] > 0
            return out
        except Exception as e:  # noqa: BLE001
            out["error"] = type(e).__name__
            if attempt + 1 < retries:
                time.sleep(15 * (attempt + 1))
                client = _make_client()
            else:
                return out
    return out


def length_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_ch: Dict[str, List[int]] = defaultdict(list)
    for r in rows:
        by_ch[r["channel"]].append(r["words"])
    stats: Dict[str, Any] = {}
    for ch, lens in sorted(by_ch.items()):
        stats[ch] = {
            "n": len(lens),
            "avg_words": round(statistics.mean(lens), 2),
            "median_words": statistics.median(lens),
            "max_words": max(lens),
            "pct_5plus": round(100 * sum(1 for w in lens if w >= 5) / len(lens), 1),
            "pct_6plus": round(100 * sum(1 for w in lens if w >= 6) / len(lens), 1),
        }
    return stats


def summarize_results(probes: List[Dict[str, Any]]) -> Dict[str, Any]:
    def bucket(w: int) -> str:
        if w <= 3:
            return "1-3"
        if w == 4:
            return "4"
        if w == 5:
            return "5"
        return "6+"

    by_ch: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    by_len: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in probes:
        by_ch[p["channel"]].append(p)
        by_len[bucket(p["words"])].append(p)

    def rate(items: List[Dict[str, Any]]) -> Dict[str, Any]:
        hits = sum(1 for x in items if x.get("hit"))
        errs = sum(1 for x in items if x.get("error"))
        resolved = [x for x in items if not x.get("error")]
        resolved_hits = sum(1 for x in resolved if x.get("hit"))
        zero_data = sum(1 for x in resolved if not x.get("hit"))
        n = len(items)
        nr = len(resolved)
        return {
            "tested": n,
            "hits": hits,
            "hit_rate_pct": round(100 * hits / n, 1) if n else 0,
            "errors": errs,
            "error_rate_pct": round(100 * errs / n, 1) if n else 0,
            "resolved": nr,
            "resolved_hit_rate_pct": round(100 * resolved_hits / nr, 1) if nr else 0,
            "zero_data": zero_data,
            "zero_data_rate_pct": round(100 * zero_data / nr, 1) if nr else 0,
            "avg_max_interest": round(
                statistics.mean(x["max_interest"] for x in items if x.get("hit")), 1
            ) if hits else 0,
        }

    return {
        "overall": rate(probes),
        "by_channel": {ch: rate(items) for ch, items in sorted(by_ch.items())},
        "by_word_bucket": {b: rate(items) for b, items in sorted(by_len.items())},
        "zero_data_keywords": [
            {"keyword": p["keyword"], "channel": p["channel"], "words": p["words"],
             "category": p.get("category")}
            for p in probes if not p.get("error") and not p.get("hit")
        ],
        "error_keywords": [
            {"keyword": p["keyword"], "channel": p["channel"], "error": p.get("error")}
            for p in probes if p.get("error")
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Calibrate keywords against Google Trends")
    ap.add_argument("--library", type=Path, default=LIBRARY)
    ap.add_argument("--sample", type=int, default=50,
                    help="Stratified sample size (ignored if --all)")
    ap.add_argument("--all", action="store_true", help="Probe entire library")
    ap.add_argument("--geo", default="US")
    ap.add_argument("--pace", type=float, default=5.0, help="Seconds between Trends calls")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dry-run", action="store_true", help="Length stats only, no network")
    ap.add_argument("--checkpoint-every", type=int, default=25,
                    help="Rewrite report every N probes during long runs")
    args = ap.parse_args()

    rows = load_keywords(args.library)
    stats = length_stats(rows)
    print(f"Library: {args.library.name}  ({len(rows)} keywords)")
    print("Length stats by channel:")
    for ch, s in stats.items():
        print(f"  {ch:18} n={s['n']:4}  avg={s['avg_words']}  max={s['max_words']}  "
              f"5+={s['pct_5plus']}%  6+={s['pct_6plus']}%")

    report: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "library": str(args.library),
        "length_stats": stats,
        "trends": None,
    }

    if args.dry_run:
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
        print(f"\nDry run — wrote {REPORT}")
        return

    if args.all:
        sample = rows
        print(f"\nProbing ALL {len(sample)} keywords on Google Trends ({args.geo}) …")
    else:
        sample = sample_rows(rows, args.sample, args.seed)
        print(f"\nProbing {len(sample)} keywords (stratified) on Google Trends ({args.geo}) …")

    PROBES.write_text("")  # truncate
    client = _make_client()
    probes: List[Dict[str, Any]] = []

    for i, row in enumerate(sample, 1):
        print(f"  [{i}/{len(sample)}] {row['keyword'][:70]}", flush=True)
        result = trends_probe(client, row["keyword"], geo=args.geo)
        probe = {**row, **result, "probed_at": datetime.now(timezone.utc).isoformat()}
        probes.append(probe)
        with PROBES.open("a") as f:
            f.write(json.dumps(probe) + "\n")

        if i % args.checkpoint_every == 0:
            report["trends"] = {
                "geo": args.geo,
                "sample_size": len(sample),
                "seed": None if args.all else args.seed,
                "mode": "all" if args.all else "sample",
                "completed": i,
                **summarize_results(probes),
            }
            REPORT.write_text(json.dumps(report, indent=2) + "\n")
            print(f"    checkpoint {i}/{len(sample)}", flush=True)

        if i < len(sample):
            time.sleep(args.pace)
            if i % 20 == 0:
                client = _make_client()  # refresh session periodically

    summary = summarize_results(probes)
    report["trends"] = {
        "geo": args.geo,
        "sample_size": len(sample),
        "seed": None if args.all else args.seed,
        "mode": "all" if args.all else "sample",
        "completed": len(sample),
        **summary,
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")

    print("\n=== Trends calibration ===")
    o = summary["overall"]
    print(f"Raw hit rate:          {o['hit_rate_pct']}% ({o['hits']}/{o['tested']})")
    print(f"API error rate:        {o['error_rate_pct']}% ({o['errors']} errors)")
    print(f"Resolved hit rate:     {o['resolved_hit_rate_pct']}% "
          f"({o['hits']}/{o['resolved']} excl. errors)")
    print(f"Zero-data (no volume): {o['zero_data_rate_pct']}% ({o['zero_data']} keywords)")
    print("By channel (resolved hit rate):")
    for ch, s in summary["by_channel"].items():
        print(f"  {ch:18} {s['resolved_hit_rate_pct']:5.1f}%  "
              f"hits={s['hits']}/{s['resolved']}  errors={s['errors']}")
    print(f"\nWrote {REPORT}")
    print(f"Wrote {PROBES} ({len(probes)} lines)")


if __name__ == "__main__":
    main()
