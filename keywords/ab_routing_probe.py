#!/usr/bin/env python3
"""Strategic A/B: does source-routing improve the FREE Google Trends hit rate?

Samples N keywords routed to 'trends' vs N routed to 'social' and probes each on
free pytrends. If routing works, trends-routed short terms should have a much
higher non-zero hit rate than long behavioral phrases (which belong on
YouTube/social, not Trends). Small sample + pacing to respect free rate limits.

    python keywords/ab_routing_probe.py --n 10 --pace 6
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from test_keyword_calibration import _make_client, trends_probe  # type: ignore

HERE = Path(__file__).parent
INDEX = HERE / "keyword_index.jsonl"


def sample(source: str, n: int, seed: int) -> list[str]:
    rows = [json.loads(l) for l in INDEX.read_text().splitlines() if l.strip()]
    pool = [r["keyword"] for r in rows if r["primary_source"] == source]
    rng = random.Random(seed)
    return rng.sample(pool, min(n, len(pool)))


def run(source: str, kws: list[str], pace: float) -> dict:
    client = _make_client()
    hits = errs = 0
    details = []
    for kw in kws:
        res = trends_probe(client, kw)
        if res["error"]:
            errs += 1
        elif res["hit"]:
            hits += 1
        details.append((kw, res["hit"], res["max_interest"], res["error"]))
        print(f"  [{source:6}] {kw[:42]:42} hit={res['hit']!s:5} "
              f"max={res['max_interest']:3} err={res['error']}")
        time.sleep(pace)
    tested = len(kws) - errs
    return {
        "source": source, "n": len(kws), "hits": hits, "errors": errs,
        "hit_rate": round(100 * hits / tested, 1) if tested else None,
        "details": details,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--pace", type=float, default=6.0)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    trends_kws = sample("trends", args.n, args.seed)
    social_kws = sample("social", args.n, args.seed)
    print(f"A/B: {len(trends_kws)} trends-routed vs {len(social_kws)} social-routed\n")

    a = run("trends", trends_kws, args.pace)
    b = run("social", social_kws, args.pace)

    print("\n=== RESULT ===")
    for r in (a, b):
        hr = f"{r['hit_rate']}%" if r["hit_rate"] is not None else "n/a (all errored)"
        print(f"  {r['source']:6}: hit_rate={hr}  ({r['hits']}/{r['n']-r['errors']} tested, "
              f"{r['errors']} errors)")
    if a["hit_rate"] is not None and b["hit_rate"] is not None:
        print(f"\n  routing lift on free Trends: "
              f"{a['hit_rate'] - b['hit_rate']:+.1f} pts (trends vs social)")


if __name__ == "__main__":
    main()
