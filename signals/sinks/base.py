"""Base class every sink implements.

A sink receives a source's normalized DataFrame plus a logical table name and
persists it. The orchestrator always writes a local parquet copy first (the
durable artifact of a run), then hands each source frame to the configured sink,
so switching from Snowflake to any other destination is a one-class change.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any, Dict


class Sink(ABC):
    #: config key, e.g. "snowflake"
    type: str = "base"

    def __init__(self, options: Dict[str, Any], run_id: str):
        self.options = options or {}
        self.run_id = run_id
        self.log = logging.getLogger(f"signals.sink.{self.type}")

    def open(self) -> None:
        """Optional: acquire a connection / prepare the destination."""

    @abstractmethod
    def write_table(self, table: str, df) -> int:
        """Persist a DataFrame under a logical table name. Returns rows written."""
        raise NotImplementedError

    def close(self) -> None:
        """Optional: release resources."""
