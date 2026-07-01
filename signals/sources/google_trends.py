"""Google Trends monthly search interest, keyword x geography.

No official API — uses the unofficial pytrends client with browser-like headers
and exponential backoff (Google 429-blocks bare/bursty requests). For each
keyword x geo we pull one monthly "search interest" series over the configured
timeframe. Optionally resolve each keyword to a language-agnostic Trends TOPIC
(entity mid) so non-English geos are not undercounted.

Value is a 0-100 index normalised WITHIN each query, i.e. a within-geo momentum
signal, NOT a cross-geo level. Adapted from the bat-data-requirements fetcher.
"""
from __future__ import annotations

import random
import time
from typing import Any, Dict, List

from .base import Source
from ..schema import Record, records_to_frame

_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                     "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


class GoogleTrendsSource(Source):
    name = "google_trends"

    def _client(self):
        from pytrends.request import TrendReq
        return TrendReq(hl="en-US", tz=0, timeout=(10, 30), retries=3,
                        backoff_factor=1.5, requests_args={"headers": _UA})

    def _resolve_topic(self, pt, keyword: str):
        """Return (query, kind) — a Trends entity mid when available, else the term."""
        try:
            sugg = pt.suggestions(keyword)
            time.sleep(2)
            pick = next((s for s in sugg if "topic" in str(s.get("type", "")).lower()), None)
            pick = pick or (sugg[0] if sugg else None)
            if pick and pick.get("mid"):
                return pick["mid"], "topic"
        except Exception as e:  # noqa: BLE001
            self.log.warning("topic resolve failed for %r: %s; using literal term", keyword, type(e).__name__)
        return keyword, "term"

    def collect(self, keywords: List[str], geos: List[str]):
        o = self.options
        timeframe = o.get("timeframe", "2010-01-01 2026-06-30")
        pace = float(o.get("pace_seconds", 25))
        resolve = bool(o.get("resolve_topics", True))
        geos = geos or [""]  # "" => worldwide

        pt = self._client()
        topics: Dict[str, tuple] = {}
        if resolve:
            for kw in keywords:
                topics[kw] = self._resolve_topic(pt, kw)
                self.log.info("resolved %r -> %s (%s)", kw, topics[kw][0], topics[kw][1])
        else:
            topics = {kw: (kw, "term") for kw in keywords}

        records: List[Record] = []
        for kw in keywords:
            q, kind = topics[kw]
            for geo in geos:
                ok = False
                for attempt in range(4):
                    try:
                        pt.build_payload([q], timeframe=timeframe, geo=geo)
                        df = pt.interest_over_time()
                        if df is not None and not df.empty:
                            for dt, r in df.iterrows():
                                if bool(r.get("isPartial", False)):
                                    continue
                                records.append(Record(
                                    source=self.name, keyword=kw, geo=(geo or "WORLD"),
                                    metric="search_interest", entity=q,
                                    value=int(r[q]), unit="interest_index_0_100_within_geo",
                                    period=dt.strftime("%Y-%m"),
                                    collected_at=self.collected_at, run_id=self.run_id,
                                    extra={"query_kind": kind},
                                ))
                        self.log.info("%s/%s: ok", kw, geo or "WORLD")
                        ok = True
                        break
                    except Exception as e:  # noqa: BLE001
                        wait = 45 * (attempt + 1) + random.uniform(0, 20)
                        self.log.warning("%s/%s attempt %d: %s -> wait %.0fs",
                                         kw, geo, attempt, type(e).__name__, wait)
                        time.sleep(wait)
                        if attempt == 1:
                            pt = self._client()
                if not ok:
                    self.log.error("%s/%s: gave up after retries", kw, geo)
                time.sleep(pace + random.uniform(0, 10))
        return records_to_frame(records)
