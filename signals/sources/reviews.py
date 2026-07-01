"""Product-review collection across many retailers via Apify.

One source, many retailers. Enable retailers in config under
``sources.reviews.retailers``; each is driven by its recipe in apify_registry.
All retailers run end-to-end from the keyword list: keyword-native ones
(Amazon, Boots, iHerb, Douglas, Rossmann) hit a search actor directly, while
Sephora, Ulta, Lookfantastic, Cult Beauty and dm use a Google-SERP discovery
hop (keyword -> product URLs) before their review actor. For any retailer you
can still pin exact products via ``sources.reviews.seed_urls.<retailer>`` — when
present, seed URLs skip discovery.

All retailers land in one normalized table with a ``retailer`` column, plus raw
JSON per (retailer, keyword) under the run's raw/ dir for provenance.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .base import Source
from .apify_runner import ApifyRunner, ApifyError, ApifyBudgetError, SegmentBudgetError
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
        global_budget = opts.get("max_usd", opts.get("budget_usd"))  # optional hard ceiling
        default_retailer_budget = opts.get("max_usd_per_retailer")     # default cap per retailer
        geo = (geos[0] if geos else None)

        raw_dir = Path(opts["_raw_dir"]) / "reviews" if opts.get("_raw_dir") else None
        runner = ApifyRunner(token=opts.get("token"), raw_dir=raw_dir, budget_usd=global_budget)

        records: List[Record] = []
        by_retailer: Dict[str, float] = {}
        try:
            for rname in enabled:
                try:
                    retailer = reg.get_retailer(rname)
                except KeyError as e:
                    self.log.warning("%s — skipping", e)
                    continue
                ovr = retailer_overrides.get(rname, {}) or {}
                ro = {**retailer.default_options, **(ovr.get("options", {}) or {})}
                actor_reviews = ovr.get("actor", retailer.reviews_actor)
                # per-retailer cap: retailer option overrides the reviews-level default
                retailer_budget = ro.get("max_usd", default_retailer_budget)
                runner.begin_segment(retailer_budget)
                self.log.info("retailer=%s mode=%s actor=%s budget=%s",
                              rname, retailer.input_mode, actor_reviews,
                              f"${retailer_budget}" if retailer_budget is not None else "none")

                seeds = seed_urls.get(rname, []) or []
                try:
                    if seeds:  # explicit seed URLs always win (skip discovery)
                        n = self._collect_urls(runner, retailer, actor_reviews, seeds,
                                               keywords, geo, ro, records)
                    elif retailer.input_mode == "keyword":
                        n = self._collect_keyword(runner, retailer, actor_reviews, keywords, geo, ro, records)
                    else:
                        n = self._collect_urls(runner, retailer, actor_reviews, [],
                                               keywords, geo, ro, records)
                    self.log.info("retailer=%s collected %d review rows", rname, n)
                except SegmentBudgetError as e:
                    self.log.warning("retailer=%s hit its budget — %s", rname, e)
                except ApifyError as e:
                    self.log.error("retailer=%s failed: %s", rname, e)
                by_retailer[rname] = round(runner.segment_spent(), 4)
                self.log.info("retailer=%s spend: $%.4f", rname, runner.segment_spent())
                runner.sleep(pace)
        except ApifyBudgetError as e:
            self.log.warning("reviews stopped early (global cap) — %s", e)
        finally:
            self.spend_usd = runner.total_usd
            self.spend_by_retailer = by_retailer
            self.log.info("reviews total Apify spend: $%.4f", runner.total_usd)

        return records_to_frame(records)

    def stats(self) -> Dict[str, Any]:
        return {
            "usd": round(getattr(self, "spend_usd", 0.0), 4),
            "usd_by_retailer": getattr(self, "spend_by_retailer", {}),
        }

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
        seen_refs: set = set()  # dedup products discovered by multiple keywords (saves $)
        for kw in keywords:
            if retailer.discover_actor:  # two-hop (keyword -> product URLs -> reviews)
                disc = runner.run_actor(
                    retailer.discover_actor, retailer.discover_input(kw, geo, ro),
                    raw_name=f"{retailer.name}_discover_{kw}")
                refs = (retailer.discover_extract or (lambda x, o: []))(disc, ro)
                refs = [r for r in refs if r not in seen_refs]
                if not refs:
                    self.log.info("retailer=%s kw=%r: no new product URLs (deduped)",
                                  retailer.name, kw)
                    continue
                seen_refs.update(refs)
                self.log.info("retailer=%s kw=%r: %d new product URLs",
                              retailer.name, kw, len(refs))
                if getattr(retailer, "reviews_per_url", False):
                    # actor accepts ONE product per run — iterate the discovered URLs
                    items = []
                    for i, ref in enumerate(refs):
                        ri = {k: v for k, v in retailer.reviews_input([ref], geo, ro).items()
                              if v is not None}
                        items += runner.run_actor(
                            actor_reviews, ri,
                            raw_name=f"{retailer.name}_reviews_{kw}_{i}")
                else:
                    run_input = {k: v for k, v in retailer.reviews_input(refs, geo, ro).items()
                                 if v is not None}
                    items = runner.run_actor(
                        actor_reviews, run_input,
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
