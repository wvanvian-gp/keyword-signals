"""Feedback loop: retire keywords that consistently return no data.

Reads completed run outputs (``data/runs/<run_id>/``), counts how many records
each keyword produced in the source it was routed to, and maintains a persistent
hit ledger. A keyword that is *attempted but returns zero records* across
``min_runs`` consecutive runs is a prune candidate. Applying the prune writes it
to ``keywords/denylist.json`` (which the generator honors) and — unless told not
to — regenerates the library + run lists so the next run skips it.

Why "attempted" matters (avoid false prunes):
  * A source that ERRORED in a run (e.g. Trends rate-limited) is inconclusive —
    its keywords are skipped for that run, not counted as zero-hit.
  * Reviews can stop mid-list at the budget cap, so a review seed only counts as
    attempted if a raw payload file exists for it in that run.
  * A keyword must be a zero across ``min_runs`` runs (default 3), so a one-off
    blip never retires it.

Trigger it anytime:  ``python -m signals.cli prune``  (dry run)
                     ``python -m signals.cli prune --apply``
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path(__file__).resolve().parents[1]
KW_DIR = REPO / "keywords"
INDEX = KW_DIR / "keywords_list.json"
LEDGER = KW_DIR / "keyword_hits.json"
DENYLIST = KW_DIR / "denylist.json"

# routed primary_source -> the source name that actually runs it
SOURCE_OF = {"trends": "google_trends", "social": "youtube", "reviews": "reviews"}


def _sanitize(name: str) -> str:
    return "".join(c if (c.isalnum() or c in "._-") else "_" for c in name)


def _load_index() -> Dict[str, str]:
    """keyword -> primary_source."""
    if not INDEX.exists():
        raise FileNotFoundError(
            f"{INDEX} missing — run keywords/export_run_lists.py first")
    data = json.loads(INDEX.read_text())
    return {k["keyword"]: k["primary_source"] for k in data["keywords"]}


def _load_ledger() -> Dict[str, Any]:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text())
    return {"processed_runs": [], "keywords": {}}


def _run_hits(run_dir: Path, ok_sources: set) -> Counter:
    """Count records per keyword across parquet tables from sources that ran ok."""
    hits: Counter = Counter()
    tables = run_dir / "tables"
    if not tables.exists():
        return hits
    import pandas as pd
    for pq in tables.glob("*.parquet"):
        try:
            df = pd.read_parquet(pq, columns=["keyword", "source", "value"])
        except Exception:
            try:
                df = pd.read_parquet(pq)
            except Exception:
                continue
        if df.empty or "keyword" not in df.columns:
            continue
        if "source" in df.columns:
            df = df[df["source"].isin(ok_sources)]
        # a "hit" = at least one record for the keyword (data came back)
        for kw in df["keyword"].dropna():
            hits[str(kw)] += 1
    return hits


def _reviews_attempted(run_dir: Path, keyword: str) -> bool:
    """A review seed was attempted iff a raw payload file exists for it."""
    raw = run_dir / "raw" / "reviews"
    if not raw.exists():
        return False
    slug = _sanitize(keyword)
    return any(slug in p.name for p in raw.glob("*.json"))


def _summary_ok_sources(run_dir: Path) -> Optional[set]:
    f = run_dir / "run_summary.json"
    if not f.exists():
        return None
    s = json.loads(f.read_text())
    return {n for n, v in (s.get("sources") or {}).items() if v.get("status") == "ok"}


def process_runs(runs_root: Path, index: Dict[str, str],
                 ledger: Dict[str, Any]) -> int:
    """Ingest any not-yet-processed run dirs into the ledger. Returns count."""
    processed = set(ledger["processed_runs"])
    run_dirs = sorted(d for d in runs_root.glob("*") if d.is_dir())
    n_new = 0
    for run_dir in run_dirs:
        run_id = run_dir.name
        if run_id in processed:
            continue
        ok = _summary_ok_sources(run_dir)
        if ok is None:
            continue  # not a finished run
        hits = _run_hits(run_dir, ok)
        for kw, psource in index.items():
            sname = SOURCE_OF.get(psource)
            if not sname or sname not in ok:
                continue  # not run this pass, or source errored → inconclusive
            if sname == "reviews" and not _reviews_attempted(run_dir, kw):
                continue  # budget cap likely skipped it → inconclusive
            rec = ledger["keywords"].setdefault(
                kw, {"attempts": 0, "hits_total": 0, "zero_streak": 0, "last_run": None})
            h = int(hits.get(kw, 0))
            rec["attempts"] += 1
            rec["hits_total"] += h
            rec["zero_streak"] = 0 if h > 0 else rec["zero_streak"] + 1
            rec["last_run"] = run_id
        ledger["processed_runs"].append(run_id)
        n_new += 1
    return n_new


def candidates(ledger: Dict[str, Any], min_runs: int) -> List[str]:
    return sorted(
        kw for kw, r in ledger["keywords"].items()
        if r["attempts"] >= min_runs and r["zero_streak"] >= min_runs
    )


def _write_denylist(cands: List[str], min_runs: int) -> None:
    existing = {}
    if DENYLIST.exists():
        d = json.loads(DENYLIST.read_text() or "{}")
        for e in d.get("keywords", []):
            existing[e["keyword"].lower()] = e
    for kw in cands:
        existing[kw.lower()] = {
            "keyword": kw,
            "reason": f"zero records across >= {min_runs} attempted runs",
        }
    DENYLIST.write_text(json.dumps({
        "purpose": "Keywords retired by the feedback loop (consistently 0-hit). "
                   "Excluded by generate_weak_signal_keywords.py. Remove an entry "
                   "to re-enable a keyword.",
        "keywords": sorted(existing.values(), key=lambda e: e["keyword"]),
    }, indent=2) + "\n")


def _regenerate() -> None:
    for script in ("generate_weak_signal_keywords.py", "export_run_lists.py"):
        subprocess.run([sys.executable, str(KW_DIR / script)], check=True,
                       stdout=subprocess.DEVNULL)


def run_prune(runs_root: Path, min_runs: int = 3, apply: bool = False,
              regenerate: bool = True) -> Dict[str, Any]:
    index = _load_index()
    ledger = _load_ledger()
    n_new = process_runs(runs_root, index, ledger)
    LEDGER.write_text(json.dumps(ledger, indent=2) + "\n")

    cands = candidates(ledger, min_runs)
    report = {
        "runs_ingested_now": n_new,
        "runs_processed_total": len(ledger["processed_runs"]),
        "keywords_tracked": len(ledger["keywords"]),
        "min_runs": min_runs,
        "prune_candidates": cands,
        "applied": False,
    }
    if apply and cands:
        _write_denylist(cands, min_runs)
        if regenerate:
            _regenerate()
        report["applied"] = True
    return report
