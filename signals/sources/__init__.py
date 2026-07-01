"""Source collectors. Register new sources here so the orchestrator can find them."""
from __future__ import annotations

from typing import Dict, Type

from .base import Source
from .google_trends import GoogleTrendsSource
from .youtube import YouTubeSource
from .reviews import ReviewsSource

# name (as used in config `run.sources`) -> Source class
REGISTRY: Dict[str, Type[Source]] = {
    GoogleTrendsSource.name: GoogleTrendsSource,
    YouTubeSource.name: YouTubeSource,
    ReviewsSource.name: ReviewsSource,
}


def get_source(name: str) -> Type[Source]:
    if name not in REGISTRY:
        raise KeyError(
            f"unknown source '{name}'. Registered: {sorted(REGISTRY)}. "
            "Add new collectors to signals/sources/ and register them here."
        )
    return REGISTRY[name]
