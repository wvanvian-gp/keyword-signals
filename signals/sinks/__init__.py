"""Sinks: where collected rows are landed. Register new sinks here."""
from __future__ import annotations

from typing import Dict, Type

from .base import Sink
from .local_parquet import LocalParquetSink
from .snowflake import SnowflakeSink

REGISTRY: Dict[str, Type[Sink]] = {
    LocalParquetSink.type: LocalParquetSink,
    SnowflakeSink.type: SnowflakeSink,
}


def get_sink(sink_type: str) -> Type[Sink]:
    if sink_type not in REGISTRY:
        raise KeyError(f"unknown sink '{sink_type}'. Registered: {sorted(REGISTRY)}")
    return REGISTRY[sink_type]
