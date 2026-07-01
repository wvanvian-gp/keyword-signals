"""The one normalized record shape every source emits.

Keeping a single long-format schema across sources means the sink is trivial
(one table per source, or one unioned table) and downstream analysis does not
have to special-case each collector. A source may add extra columns (they are
preserved), but must always populate these core fields.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Optional

# Core columns present on every emitted row, in a stable order.
CORE_COLUMNS = [
    "source",        # collector name, e.g. "google_trends", "amazon"
    "keyword",       # the input keyword this row was collected for
    "geo",           # geography/marketplace, e.g. "US", "GB" (source-defined)
    "entity",        # what the row is about (product title, topic, query...)
    "metric",        # the measured thing, e.g. "search_interest", "price"
    "value",         # numeric value when applicable (else None)
    "unit",          # unit / interpretation of value
    "period",        # time bucket the value refers to (YYYY-MM / YYYY-MM-DD), else None
    "collected_at",  # ISO date the row was collected
    "run_id",        # the run this row belongs to
]


@dataclass
class Record:
    source: str
    keyword: str
    metric: str
    geo: Optional[str] = None
    entity: Optional[str] = None
    value: Optional[float] = None
    unit: Optional[str] = None
    period: Optional[str] = None
    collected_at: Optional[str] = None
    run_id: Optional[str] = None
    # Source-specific fields (asin, brand, rating, url, source_ref, ...). These
    # are flattened into the row and preserved through to the sink.
    extra: Dict[str, Any] = field(default_factory=dict)

    def as_row(self) -> Dict[str, Any]:
        row = {k: getattr(self, k) for k in CORE_COLUMNS if k != "extra" and hasattr(self, k)}
        # ensure all core columns exist even if not set on the dataclass
        for c in CORE_COLUMNS:
            row.setdefault(c, getattr(self, c, None))
        row.update(self.extra or {})
        return row


def records_to_frame(records):
    """List[Record] -> pandas.DataFrame with core columns first."""
    import pandas as pd

    rows = [r.as_row() if isinstance(r, Record) else dict(r) for r in records]
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=CORE_COLUMNS)
    ordered = CORE_COLUMNS + [c for c in df.columns if c not in CORE_COLUMNS]
    return df[ordered]
