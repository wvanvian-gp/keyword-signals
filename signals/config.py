"""Load and validate the run configuration (YAML).

One config file describes a whole run: the keywords, the geographies, which
sources to collect, and where to land the data (the sink). Everything the
pipeline does is derived from this object, so a run is fully reproducible from
its config plus the source credentials in the environment.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

import yaml


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    keywords: List[str]
    geos: List[str]
    sources: List[str]                       # enabled source names
    source_options: Dict[str, Dict[str, Any]]  # per-source options
    sink_type: str                           # "snowflake" | "local_parquet"
    sink_options: Dict[str, Any]
    raw: Dict[str, Any] = field(default_factory=dict)

    def options_for(self, source_name: str) -> Dict[str, Any]:
        opts = dict(self.source_options.get(source_name, {}) or {})
        opts.pop("keywords", None)  # routing handled by keywords_for(), not passed as an option
        return opts

    def keywords_for(self, source_name: str) -> List[str]:
        """Per-source keyword routing.

        A source may override the run-level keyword list via
        ``sources.<name>.keywords`` (e.g. send short searchable terms to Trends
        and product seeds to reviews). Falls back to run.keywords.
        """
        src_kw = (self.source_options.get(source_name, {}) or {}).get("keywords")
        if src_kw:
            return [str(k) for k in src_kw]
        return self.keywords


def _expand_env(value):
    """Recursively expand ${VAR} / $VAR in strings so secrets stay out of YAML."""
    if isinstance(value, str):
        return os.path.expandvars(value)
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    return value


def load_config(path: str) -> Config:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"config file not found: {p}")
    data = yaml.safe_load(p.read_text()) or {}
    data = _expand_env(data)

    run = data.get("run", {}) or {}
    keywords = run.get("keywords") or []
    geos = run.get("geos") or []
    sources = run.get("sources") or []
    source_options = data.get("sources", {}) or {}

    if not sources:
        raise ConfigError("run.sources is empty — enable at least one source")
    # keywords may be supplied globally (run.keywords) or per-source
    # (sources.<name>.keywords). Require at least one of the two.
    has_per_source_kw = any(
        (source_options.get(s, {}) or {}).get("keywords") for s in sources
    )
    if not keywords and not has_per_source_kw:
        raise ConfigError(
            "no keywords — set run.keywords or sources.<name>.keywords for every source"
        )

    sink = data.get("sink", {}) or {}
    sink_type = sink.get("type")
    if not sink_type:
        raise ConfigError("sink.type is required (e.g. 'snowflake' or 'local_parquet')")
    sink_options = sink.get(sink_type, {}) or {}

    return Config(
        keywords=[str(k) for k in keywords],
        geos=[str(g) for g in geos],
        sources=[str(s) for s in sources],
        source_options=source_options,
        sink_type=str(sink_type),
        sink_options=sink_options,
        raw=data,
    )
