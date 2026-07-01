"""Run the pipeline: for each enabled source, collect -> local parquet -> sink.

The orchestrator is deliberately thin. It owns the run identity (run_id +
collected_at + a per-run raw/ dir), iterates the configured sources, always
writes a durable local parquet copy of each source's output, and then hands the
same frame to the configured sink. A failure in one source is logged and does
not stop the others.
"""
from __future__ import annotations

import datetime as _dt
import logging
import time
from pathlib import Path
from typing import Any, Dict, List

from .config import Config
from .sources import get_source
from .sinks import get_sink

log = logging.getLogger("signals.orchestrator")


def _run_id() -> str:
    return _dt.datetime.now().strftime("%Y%m%dT%H%M%S")


def run(cfg: Config, run_root: str = "data/runs", also_local: bool = True) -> Dict[str, Any]:
    run_id = _run_id()
    collected_at = _dt.date.today().isoformat()
    run_dir = Path(run_root) / run_id
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    log.info("run %s | keywords=%d geos=%s sources=%s sink=%s",
             run_id, len(cfg.keywords), cfg.geos, cfg.sources, cfg.sink_type)

    # sink
    sink = get_sink(cfg.sink_type)(cfg.sink_options, run_id)
    sink.open()

    # always keep a local parquet copy of the run
    local_sink = None
    if also_local and cfg.sink_type != "local_parquet":
        from .sinks.local_parquet import LocalParquetSink
        local_sink = LocalParquetSink({"dir": str(run_dir / "tables")}, run_id)

    summary: Dict[str, Any] = {"run_id": run_id, "run_dir": str(run_dir), "sources": {}}
    try:
        for name in cfg.sources:
            opts = cfg.options_for(name)
            opts["_raw_dir"] = str(raw_dir)
            SourceCls = get_source(name)
            src = SourceCls(opts, run_id=run_id, collected_at=collected_at)
            kws = cfg.keywords_for(name)
            t0 = time.time()
            log.info("source %s: %d keywords", name, len(kws))
            try:
                df = src.collect(kws, cfg.geos)
            except Exception as exc:  # noqa: BLE001
                log.exception("source %s failed: %s", name, exc)
                summary["sources"][name] = {"status": "error", "error": str(exc)}
                continue
            rows = 0 if df is None else len(df)
            table = src.table_name()
            if local_sink is not None and rows:
                local_sink.write_table(table, df)
            written = sink.write_table(table, df) if rows else 0
            entry = {
                "status": "ok", "rows": rows, "written": written,
                "seconds": round(time.time() - t0, 1), "table": table,
            }
            try:
                entry.update(src.stats() or {})
            except Exception:  # noqa: BLE001
                pass
            summary["sources"][name] = entry
            log.info("source %s done: %d rows in %.1fs", name, rows, time.time() - t0)
    finally:
        sink.close()

    summary["usd_total"] = round(
        sum(s.get("usd", 0) or 0 for s in summary["sources"].values()), 4
    )
    (run_dir / "run_summary.json").write_text(__import__("json").dumps(summary, indent=2))
    return summary
