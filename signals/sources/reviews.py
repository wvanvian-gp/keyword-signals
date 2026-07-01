"""Product-review collection across many retailers via Apify.

One source, many retailers. Enable retailers in config under
``sources.reviews.retailers``; each is driven by its recipe in apify_registry.
Keyword-native retailers (Amazon, Boots, iHerb, Douglas, Rossmann) run
end-to-end from the keyword list. URL-only retailers (Sephora, Ulta,
Lookfantastic, Cult Beauty, dm) read product URLs from
``sources.reviews.seed_urls.<retailer>`` (or use a discovery hop when defined).

All retailers land in one normalized table with a ``retailer`` column, plus raw
JSON per (retailer, keyword) under the run's raw/ dir for provenance.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .base import Source
from .apify_runner import ApifyRunner, ApifyError
from . import apify_registry as reg
from ..schema import Record, records_to_frame


def _to_float(v):
    try:
        if v is None or v == "":
            return None
        return float(str(v).split()[0].replace(",", "."))
    except (ValueError, TypeError):
        return None


class ReviewsSource(Source):
    name = "reviews"

    def collect(self, keywords: List[str], geos: List[str]):
        opts = self.options
        enabled = opts.get("retailers")
        if isinstance(enabled, dict):
            retailer_overrides = enabled
            enabled = list(enabled.keys())
        else:
            enabled = enabled or reg.KEYWORD_NATIVE
            retailer_overrides = {}
        seed_urls = opts.get("seed_urls", {}) or {}
        pace = float(opts.get("pace_seconds", 2))
        geo = (geos[0] if geos else None)

        raw_dir = Path(opts["_raw_dir"]) / "reviews" if opts.get("_raw_dir") else None
        runner = ApifyRunner(token=opts.get("token"), raw_dir=raw_dir)

        records: List[Record] = []
        for rname in enabled:
            try:
                retailer = reg.get_retailer(rname)
            except KeyError as e:
                self.log.warning("%s — skipping", e)
                continue
            ovr = retailer_overrides.get(rname, {}) or {}
            ro = {**retailer.default_options, **(ovr.get("options", {}) or {})}
            actor_reviews = ovr.get("actor", retailer.reviews_actor)
            self.log.info("retailer=%s mode=%s actor=%s", rname, retailer.input_mode, actor_reviews)

            try:
                if retailer.input_mode == "keyword":
                    n = self._collect_keyword(runner, retailer, actor_reviews, keywords, geo, ro, records)
                else:
                    n = self._collect_urls(runner, retailer, actor_reviews, seed_urls.get(rname, []),
                                           keywords, geo, ro, records)
                self.log.info("retailer=%s collected %d review rows", rname, n)
            except ApifyError as e:
                self.log.error("retailer=%s failed: %s", rname, e)
            runner.sleep(pace)

        return records_to_frame(records)

    def _emit(self, retailer, items, keyword, geo, records: List[Record]) -> int:
        n = 0
        for it in items or []:
            m = retailer.map_review(it)
            records.append(Record(
                source=self.name, keyword=keyword, geo=geo,
                metric="product_review", entity=m.get("entity"),
                value=_to_float(m.get("value")), unit=m.get("unit"),
                period=(str(m.get("period")) if m.get("period") is not None else None),
                collected_at=self.collected_at, run_id=self.run_id,
                extra={"retailer": retailer.name, **(m.get("extra") or {})},
            ))
            n += 1
        return n

    def _collect_keyword(self, runner, retailer, actor_reviews, keywords, geo, ro, records) -> int:
        n = 0
        for kw in keywords:
            if retailer.discover_actor:  # two-hop (e.g. Amazon)
                disc = runner.run_actor(
                    retailer.discover_actor, retailer.discover_input(kw, geo, ro),
                    raw_name=f"{retailer.name}_discover_{kw}")
                refs = (retailer.discover_extract or (lambda x: []))(disc)
                if not refs:
                    continue
                items = runner.run_actor(
                    actor_reviews, retailer.reviews_input(refs, geo, ro),
                    raw_name=f"{retailer.name}_reviews_{kw}")
            else:  # single-hop keyword-native
                run_input = {k: v for k, v in retailer.reviews_input([kw], geo, ro).items() if v is not None}
                items = runner.run_actor(actor_reviews, run_input, raw_name=f"{retailer.name}_{kw}")
            n += self._emit(retailer, items, kw, geo, records)
            runner.sleep(1)
        return n

    def _collect_urls(self, runner, retailer, actor_reviews, urls, keywords, geo, ro, records) -> int:
        if not urls:
            self.log.warning(
                "retailer=%s is URL-only and no seed_urls provided — skipping. "
                "Add sources.reviews.seed_urls.%s: [<product urls>].", retailer.name, retailer.name)
            return 0
        run_input = {k: v for k, v in retailer.reviews_input(urls, geo, ro).items() if v is not None}
        items = runner.run_actor(actor_reviews, run_input, raw_name=f"{retailer.name}_seed")
        # keyword attribution isn't available for seed-URL runs; tag with the run's keywords joined
        return self._emit(retailer, items, ";".join(keywords)[:100], geo, records)
