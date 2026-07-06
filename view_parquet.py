#!/usr/bin/env python3
"""Quick viewer for the parquet files this pipeline writes.

    .venv/bin/python view_parquet.py                    # summarize every file in data/out
    .venv/bin/python view_parquet.py data/out/reviews.parquet   # show one file in detail
    .venv/bin/python view_parquet.py reviews             # shorthand for data/out/reviews.parquet
    .venv/bin/python view_parquet.py reviews --rows 20   # more rows
    .venv/bin/python view_parquet.py reviews --csv out.csv  # dump to CSV for a spreadsheet
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

DEFAULT_DIR = Path("data/out")


def _resolve(target: str) -> Path:
    p = Path(target)
    if p.exists():
        return p
    # allow bare source names like "reviews"
    guess = DEFAULT_DIR / f"{target}.parquet"
    if guess.exists():
        return guess
    sys.exit(f"not found: {target} (tried {p} and {guess})")


def _show(path: Path, rows: int, csv: str | None) -> None:
    df = pd.read_parquet(path)
    print(f"\n=== {path}  ({len(df):,} rows x {len(df.columns)} cols) ===")
    print("columns:", list(df.columns))
    with pd.option_context(
        "display.max_columns", None,
        "display.width", 200,
        "display.max_colwidth", 60,
    ):
        print(df.head(rows))
    if csv:
        df.to_csv(csv, index=False)
        print(f"\nwrote full table -> {csv}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?",
                    help="parquet file or source name; omit to summarize data/out/")
    ap.add_argument("--rows", type=int, default=10, help="rows to preview (default 10)")
    ap.add_argument("--csv", help="also dump the full table to this CSV path")
    args = ap.parse_args(argv)

    if args.target:
        _show(_resolve(args.target), args.rows, args.csv)
        return 0

    files = sorted(DEFAULT_DIR.glob("*.parquet"))
    if not files:
        sys.exit(f"no parquet files in {DEFAULT_DIR}/ yet — run the pipeline first")
    for f in files:
        _show(f, args.rows, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
