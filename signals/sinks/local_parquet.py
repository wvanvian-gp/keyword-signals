"""Local parquet sink — the always-on default and fallback.

Writes one parquet file per table under ``dir`` (default ``data/out``). Handy for
dry runs, offline development, and as the durable local copy of every run even
when the primary sink is Snowflake.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .base import Sink


class LocalParquetSink(Sink):
    type = "local_parquet"

    def __init__(self, options: Dict[str, Any], run_id: str):
        super().__init__(options, run_id)
        self.dir = Path(self.options.get("dir", "data/out"))
        self.dir.mkdir(parents=True, exist_ok=True)

    def write_table(self, table: str, df) -> int:
        if df is None or len(df) == 0:
            self.log.info("table=%s empty — nothing written", table)
            return 0
        path = self.dir / f"{table}.parquet"
        # object columns holding lists/dicts (e.g. nested reviews) -> JSON strings
        out = df.copy()
        import json as _json
        for col in out.columns:
            if out[col].apply(lambda v: isinstance(v, (list, dict))).any():
                out[col] = out[col].apply(lambda v: _json.dumps(v, default=str) if isinstance(v, (list, dict)) else v)
        out.to_parquet(path, index=False)
        self.log.info("table=%s wrote %d rows -> %s", table, len(out), path)
        return len(out)
