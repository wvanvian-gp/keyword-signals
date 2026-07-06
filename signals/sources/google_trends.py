"""Google Trends search interest and related-query signals.

Two backends:

  * ``pytrends`` (default) — free unofficial client; slow and rate-limited.
  * ``apify`` — paid Apify actor with proxies/retries; batches up to 5 keywords
    per request (Google's comparison limit). Uses the shared :class:`ApifyRunner`
    for spend tracking, budget caps, and clean shutdown.

Interest-over-time rows use the same ``search_interest`` metric as before (0–100
within-geo index). Apify also emits ``top_related_query`` / ``rising_related_query``
rows when ``data_types`` includes ``related_queries``.
"""
from __future__ import annotations

import json
import random
import re
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .apify_runner import ApifyBudgetError, ApifyRunner
from .base import Source
from ..schema import Record, records_to_frame

DEFAULT_APIFY_ACTOR = "khadinakbar/google-trends-scraper"
_APIFY_BATCH = 5  # Google Trends comparison limit

_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


def _chunks(items: List[str], size: int) -> Iterable[List[str]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class GoogleTrendsSource(Source):
    name = "google_trends"

    def __init__(self, options: Dict[str, Any], run_id: str, collected_at: str):
        super().__init__(options, run_id, collected_at)
        self.spend_usd = 0.0
        self.backend = (self.options.get("backend") or "pytrends").lower()

    def stats(self) -> Dict[str, Any]:
        if self.backend == "apify":
            return {"usd": round(self.spend_usd, 4), "backend": "apify"}
        return {"backend": "pytrends"}

    def collect(self, keywords: List[str], geos: List[str]):
        if self.backend == "apify":
            return self._collect_apify(keywords, geos)
        return self._collect_pytrends(keywords, geos)

    # ---- pytrends (free backend, hardened against rate-limit blocks) --------
    def _client(self):
        from pytrends.request import TrendReq
        # retries=0/backoff=0 on purpose: pytrends 4.9.2 builds a urllib3 Retry
        # with the `method_whitelist` kwarg, which urllib3>=2.0 removed (renamed
        # to `allowed_methods`), so any retries>0 raises TypeError. We disable
        # pytrends' internal retry and rely on this source's own retry/cooldown
        # loop below, which handles 429 blocks far more carefully anyway.
        return TrendReq(
            hl="en-US", tz=0, timeout=(10, 30), retries=0,
            backoff_factor=0, requests_args={"headers": _UA},
        )

    @staticmethod
    def _is_block(exc: Exception) -> bool:
        """True if the exception looks like a Google rate-limit / block (429)."""
        try:
            from pytrends.exceptions import TooManyRequestsError  # type: ignore
            if isinstance(exc, TooManyRequestsError):
                return True
        except Exception:  # noqa: BLE001
            pass
        s = str(exc).lower()
        return "429" in s or "too many requests" in s or "rate limit" in s

    def _resolve_topic(self, pt, keyword: str):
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

    # ---- resumable progress (skip work already done; survive a mid-run block) --
    def _state_file(self) -> Optional[Path]:
        raw = self.options.get("state_path", "data/state/google_trends_progress.json")
        if not raw:
            return None
        return Path(raw)

    def _load_state(self) -> set:
        f = self._state_file()
        if f and f.exists():
            try:
                return set(json.loads(f.read_text()).get("done", []))
            except Exception:  # noqa: BLE001
                return set()
        return set()

    def _save_state(self, done: set) -> None:
        f = self._state_file()
        if not f:
            return
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"done": sorted(done)}))
        except Exception:  # noqa: BLE001
            pass

    def _clear_state(self) -> None:
        f = self._state_file()
        if f and f.exists():
            try:
                f.unlink()
            except Exception:  # noqa: BLE001
                pass

    def _fetch_one(self, pt, kw: str, q: str, kind: str, geo: str,
                   timeframe: str, records: List[Record]) -> str:
        """One interest-over-time call. Returns 'ok' | 'empty' | 'block' | 'error'."""
        try:
            pt.build_payload([q], timeframe=timeframe, geo=geo)
            df = pt.interest_over_time()
        except Exception as e:  # noqa: BLE001
            print(f"google_trends: {type(e).__name__} on {kw}/{geo or 'WORLD'}: {e}")
            return "block" if self._is_block(e) else "error"
        if df is None or df.empty:
            return "empty"
        for dt, r in df.iterrows():
            if bool(r.get("isPartial", False)):
                continue
            records.append(Record(
                source=self.name, keyword=kw, geo=(geo or "WORLD"),
                metric="search_interest", entity=q,
                value=int(r[q]), unit="interest_index_0_100_within_geo",
                period=dt.strftime("%Y-%m"),
                collected_at=self.collected_at, run_id=self.run_id,
                extra={"query_kind": kind, "backend": "pytrends"},
            ))
        return "ok"

    def _collect_pytrends(self, keywords: List[str], geos: List[str]):
        o = self.options
        timeframe = o.get("timeframe", "2010-01-01 2026-06-30")
        base_pace = float(o.get("pace_seconds", 25))
        pace_max = float(o.get("pace_max_seconds", 180))
        pace_growth = float(o.get("pace_growth", 1.5))
        max_strikes = int(o.get("max_block_strikes", 6))       # consecutive 429s -> stop
        cooldown_base = float(o.get("block_cooldown_seconds", 60))
        cooldown_max = float(o.get("block_cooldown_max", 1800))
        max_key_retries = int(o.get("max_key_retries", 2))
        shuffle = bool(o.get("shuffle", True))
        cap = int(o.get("max_keywords_per_run", 0))            # 0 = all
        resolve = bool(o.get("resolve_topics", True))
        geos = geos or [""]

        order = list(keywords)
        if shuffle:  # spread load so a block doesn't always starve the same tail
            random.shuffle(order)
        if cap:
            order = order[:cap]

        done = self._load_state()
        pt = self._client()
        topics: Dict[str, tuple] = {}
        for kw in order:
            topics[kw] = self._resolve_topic(pt, kw) if resolve else (kw, "term")

        records: List[Record] = []
        queue: deque[Tuple[str, str]] = deque(
            (kw, geo) for kw in order for geo in geos
            if f"{geo}\t{kw}" not in done
        )
        retries: Dict[str, int] = {}
        current_pace = base_pace
        consecutive_block = 0
        stats = {"ok": 0, "empty": 0, "blocked": 0, "gave_up": 0}
        blocked_out = False

        while queue:
            kw, geo = queue.popleft()
            key = f"{geo}\t{kw}"
            q, kind = topics[kw]
            status = self._fetch_one(pt, kw, q, kind, geo, timeframe, records)

            if status in ("ok", "empty"):
                consecutive_block = 0
                stats[status] += 1
                done.add(key)
                self._save_state(done)
                self.log.info("%s/%s: %s", kw, geo or "WORLD", status)
                current_pace = max(base_pace, current_pace * 0.9)  # ease back down
                time.sleep(current_pace + random.uniform(0, 10))

            elif status == "block":
                consecutive_block += 1
                stats["blocked"] += 1
                if consecutive_block >= max_strikes:
                    self.log.error(
                        "google_trends: %d consecutive blocks — stopping this run to "
                        "avoid a longer ban (progress saved, resumes next run)",
                        consecutive_block)
                    blocked_out = True
                    break
                cooldown = min(cooldown_base * (2 ** (consecutive_block - 1)), cooldown_max)
                cooldown += random.uniform(0, 15)
                self.log.warning("blocked (429) on %r — cooldown %.0fs (strike %d/%d)",
                                 kw, cooldown, consecutive_block, max_strikes)
                pt = self._client()              # fresh session
                time.sleep(cooldown)
                current_pace = min(current_pace * pace_growth, pace_max)  # slow down
                r = retries.get(key, 0)
                if r < max_key_retries:          # requeue to try again later
                    retries[key] = r + 1
                    queue.append((kw, geo))

            else:  # transient error
                r = retries.get(key, 0)
                if r < max_key_retries:
                    retries[key] = r + 1
                    queue.append((kw, geo))
                    time.sleep(min(base_pace, 20) + random.uniform(0, 10))
                else:
                    stats["gave_up"] += 1
                    self.log.error("%s/%s: gave up after %d retries", kw, geo, r)

        # a fully drained queue (not a block-out) means the pass completed: reset
        # progress so the next run re-collects fresh data.
        if not blocked_out and not queue:
            self._clear_state()
        self.log.info("google_trends pytrends done: %s", stats)
        return records_to_frame(records)

    # ---- Apify backend -----------------------------------------------------
    def _collect_apify(self, keywords: List[str], geos: List[str]):
        o = self.options
        raw_dir = Path(o["_raw_dir"]) if o.get("_raw_dir") else None
        runner = ApifyRunner(
            token=o.get("token"),
            raw_dir=raw_dir,
            budget_usd=o.get("max_usd"),
        )
        actor = o.get("actor", DEFAULT_APIFY_ACTOR)
        timeframe = o.get("timeframe", "today 12-m")
        custom_range = o.get("custom_time_range")
        data_types = o.get("data_types") or ["interest_over_time", "related_queries"]
        pace = float(o.get("pace_seconds", 2))
        geos = geos or ["US"]

        records: List[Record] = []
        stopped = False
        for geo in geos:
            for batch_idx, batch in enumerate(_chunks(keywords, _APIFY_BATCH)):
                run_input: Dict[str, Any] = {
                    "keywords": batch,
                    "geo": geo,
                    "timeframe": timeframe,
                    "dataTypes": data_types,
                }
                if custom_range:
                    run_input["customTimeRange"] = custom_range
                raw_name = f"trends_{geo}_batch{batch_idx}"
                try:
                    items = runner.run_actor(actor, run_input, raw_name=raw_name)
                    n = self._map_apify_items(items, geo, records)
                    self.log.info("apify trends %s batch %d: %d items -> %d rows",
                                  geo, batch_idx, len(items), n)
                except ApifyBudgetError as exc:
                    self.log.warning("Apify trends stopped — %s", exc)
                    stopped = True
                    break
                except Exception as exc:  # noqa: BLE001
                    self.log.exception("apify trends batch failed (%s): %s", geo, exc)
                if not stopped:
                    runner.sleep(pace)
            if stopped:
                break

        self.spend_usd = runner.total_usd
        return records_to_frame(records)

    def _map_apify_items(self, items: List[Dict[str, Any]], geo: str, records: List[Record]) -> int:
        before = len(records)
        for item in items:
            typ = (item.get("type") or "").lower()
            kw = item.get("keyword") or ""
            item_geo = item.get("geo") or geo or "WORLD"

            if typ == "interest_over_time":
                if item.get("is_partial"):
                    continue
                val = item.get("value")
                if val is None:
                    continue
                records.append(Record(
                    source=self.name,
                    keyword=kw,
                    geo=item_geo,
                    metric="search_interest",
                    entity=kw,
                    value=float(val),
                    unit="interest_index_0_100_within_geo",
                    period=self._apify_period(item),
                    collected_at=self.collected_at,
                    run_id=self.run_id,
                    extra={
                        "backend": "apify",
                        "trends_type": typ,
                        "date_label": item.get("date"),
                        "period_label": item.get("period"),
                        "source_url": item.get("source_url"),
                    },
                ))
            elif typ == "related_query":
                rq = item.get("related_query")
                if not rq:
                    continue
                metric = "rising_related_query" if item.get("is_rising") else "top_related_query"
                records.append(Record(
                    source=self.name,
                    keyword=kw,
                    geo=item_geo,
                    metric=metric,
                    entity=rq,
                    value=float(item.get("value") or 0),
                    unit="relative_interest_0_100",
                    period=None,
                    collected_at=self.collected_at,
                    run_id=self.run_id,
                    extra={
                        "backend": "apify",
                        "trends_type": typ,
                        "is_rising": item.get("is_rising"),
                        "formatted_value": item.get("formatted_value"),
                        "source_url": item.get("source_url"),
                    },
                ))
            elif typ == "interest_by_region" and item.get("value") is not None:
                records.append(Record(
                    source=self.name,
                    keyword=kw,
                    geo=item_geo,
                    metric="search_interest_by_region",
                    entity=item.get("geo_name") or item.get("geo_code"),
                    value=float(item.get("value")),
                    unit="interest_index_0_100_within_geo",
                    period=None,
                    collected_at=self.collected_at,
                    run_id=self.run_id,
                    extra={
                        "backend": "apify",
                        "trends_type": typ,
                        "geo_code": item.get("geo_code"),
                        "source_url": item.get("source_url"),
                    },
                ))
        return len(records) - before

    @staticmethod
    def _apify_period(item: Dict[str, Any]) -> Optional[str]:
        date_str = (item.get("date") or "").strip()
        for fmt in ("%b %d, %Y", "%B %d, %Y"):
            try:
                return datetime.strptime(date_str, fmt).strftime("%Y-%m")
            except ValueError:
                pass
        # e.g. "Mar 17 – 23, 2024" or "Mar 17-23, 2024"
        m = re.search(r"(\w{3,9})\s+\d{1,2}\s*[–-]\s*\d{1,2},?\s*(\d{4})", item.get("period") or "")
        if m:
            try:
                return datetime.strptime(f"{m.group(1)} 1, {m.group(2)}", "%b %d, %Y").strftime("%Y-%m")
            except ValueError:
                pass
        return item.get("period") or date_str or None
