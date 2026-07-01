"""Base class every source collector implements.

A source takes the run's keywords + geos + its own options, does whatever it
needs to (call an API, scrape via Apify, ...), and returns a normalized
pandas.DataFrame (see signals.schema). The orchestrator handles persistence, so
sources never talk to the sink directly — this is what makes new sources (e.g.
Sephora, Ulta) drop-in: implement collect() and register the class.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, List


class Source(ABC):
    #: config key / identifier, e.g. "google_trends"
    name: str = "base"

    def __init__(self, options: Dict[str, Any], run_id: str, collected_at: str):
        self.options = options or {}
        self.run_id = run_id
        self.collected_at = collected_at
        self.log = logging.getLogger(f"signals.source.{self.name}")

    @abstractmethod
    def collect(self, keywords: List[str], geos: List[str]):
        """Return a pandas.DataFrame of normalized rows (see schema.CORE_COLUMNS).

        Implementations should be resumable/idempotent where the upstream is
        rate-limited, and must never raise for a single keyword/geo failure —
        log and continue so one bad cell does not sink the whole run.
        """
        raise NotImplementedError

    def table_name(self) -> str:
        """Sink table name for this source's rows (sink may prefix/namespace)."""
        return self.name

    def stats(self) -> Dict[str, Any]:
        """Optional per-source metrics (e.g. Apify spend) merged into the run summary."""
        return {}
