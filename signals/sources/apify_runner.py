"""Thin, reusable wrapper around the Apify client.

Every retailer review actor is called the same way: build an input dict, run the
actor, iterate the dataset, optionally save the untouched items as raw JSON for
provenance (a habit worth keeping — auditability of every scraped figure). This
module knows nothing about specific retailers; the per-retailer specifics live
in apify_registry.py.

Three safety features live here because they are cross-cutting:

  * cost tracking — every finished run's ``usageTotalUsd`` is summed into
    ``total_usd`` so a run's spend is auditable locally (not just in the Apify
    dashboard).
  * budget cap — an optional ``budget_usd`` stops new actor runs once cumulative
    spend crosses the limit (raises ``ApifyBudgetError``).
  * clean shutdown — actors are launched with ``start()`` + ``wait_for_finish()``
    so we always hold the active run id; on any interruption (Ctrl-C, SIGTERM, or
    an exception) the in-flight run is aborted instead of being left to bill to
    completion. SIGKILL (kill -9) is uncatchable and cannot be handled.
"""
from __future__ import annotations

import json
import logging
import os
import signal
import time
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional


class ApifyError(RuntimeError):
    pass


class ApifyBudgetError(RuntimeError):
    """Raised when cumulative spend hits the global budget.

    Deliberately NOT a subclass of ApifyError so it bubbles past per-retailer
    error handling and stops the whole reviews source.
    """


class SegmentBudgetError(RuntimeError):
    """Raised when spend within the current segment (one retailer) hits its cap.

    Caught per-retailer so we stop that retailer and move on to the next one,
    rather than stopping the whole source.
    """


def get_token(explicit: Optional[str] = None) -> str:
    token = explicit or os.environ.get("APIFY_TOKEN") or os.environ.get("APIFY_API_TOKEN")
    if not token:
        raise ApifyError(
            "no Apify token — set APIFY_TOKEN in the environment (or apify.token in config)"
        )
    return token


class ApifyRunner:
    def __init__(
        self,
        token: Optional[str] = None,
        raw_dir: Optional[Path] = None,
        budget_usd: Optional[float] = None,
    ):
        # Imported lazily so the package imports fine without apify-client installed
        from apify_client import ApifyClient

        self.client = ApifyClient(get_token(token))
        self.raw_dir = Path(raw_dir) if raw_dir else None
        if self.raw_dir:
            self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.budget_usd = float(budget_usd) if budget_usd is not None else None
        self.total_usd = 0.0
        self._segment_start_usd = 0.0
        self._segment_budget: Optional[float] = None
        self._active_run_id: Optional[str] = None
        self.log = logging.getLogger("signals.apify")
        self._install_signal_handlers()

    # ---- budget ----
    def over_budget(self) -> bool:
        return self.budget_usd is not None and self.total_usd >= self.budget_usd

    def begin_segment(self, budget_usd: Optional[float]) -> None:
        """Start a spend segment (e.g. one retailer) with its own optional cap."""
        self._segment_start_usd = self.total_usd
        self._segment_budget = float(budget_usd) if budget_usd is not None else None

    def segment_spent(self) -> float:
        return self.total_usd - self._segment_start_usd

    def _check_budget(self) -> None:
        if self.over_budget():
            raise ApifyBudgetError(
                f"global budget reached: spent ${self.total_usd:.4f} of ${self.budget_usd:.4f} limit"
            )
        if self._segment_budget is not None and self.segment_spent() >= self._segment_budget:
            raise SegmentBudgetError(
                f"retailer budget reached: spent ${self.segment_spent():.4f} "
                f"of ${self._segment_budget:.4f} limit"
            )

    # ---- clean shutdown ----
    def _install_signal_handlers(self) -> None:
        def _handler(signum, _frame):
            raise KeyboardInterrupt(f"received signal {signum}")

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _handler)
            except (ValueError, OSError):
                pass  # not in the main thread — best effort

    def _abort(self, run_id: str) -> None:
        try:
            self.client.run(run_id).abort()
            self.log.warning("aborted in-flight Apify run %s", run_id)
        except Exception as exc:  # noqa: BLE001
            self.log.error("failed to abort run %s: %s", run_id, exc)

    def run_actor(
        self,
        actor: str,
        run_input: Dict[str, Any],
        raw_name: Optional[str] = None,
        timeout_secs: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Run an actor to completion and return the dataset items as dicts.

        Saves the raw items (plus this run's cost) to raw_dir/<raw_name>.json when
        a raw_dir + name are set. Never raises for empty output — returns [] so one
        dead keyword does not sink the whole run; only genuine client/actor errors
        (ApifyError) or a budget stop (ApifyBudgetError) propagate.
        """
        self._check_budget()

        # apify-client >=3 returns Pydantic Run models (attribute access, not
        # dict) and takes the run timeout as a timedelta `run_timeout` rather
        # than the old `timeout_secs` int.
        run_timeout = timedelta(seconds=timeout_secs) if timeout_secs else None
        try:
            run = self.client.actor(actor).start(run_input=run_input, run_timeout=run_timeout)
        except Exception as exc:  # noqa: BLE001
            raise ApifyError(f"actor {actor} failed to start: {exc}") from exc

        run_id = run.id
        self._active_run_id = run_id
        try:
            run = self.client.run(run_id).wait_for_finish()
        except BaseException:  # includes KeyboardInterrupt / SystemExit
            self._abort(run_id)
            raise
        finally:
            self._active_run_id = None

        if not run:
            return []

        # finalized run detail carries the settled usage_total_usd
        info = self.client.run(run_id).get() or run
        usd = float(info.usage_total_usd or 0.0)
        self.total_usd += usd
        self.log.info("actor %s finished: $%.4f (run total $%.4f)", actor, usd, self.total_usd)

        items: List[Dict[str, Any]] = list(
            self.client.dataset(run.default_dataset_id).iterate_items()
        )

        if self.raw_dir and raw_name:
            safe = "".join(c if (c.isalnum() or c in "._-") else "_" for c in raw_name)
            (self.raw_dir / f"{safe}.json").write_text(
                json.dumps(
                    {
                        "actor": actor,
                        "run_id": run_id,
                        "usage_total_usd": usd,
                        "input": run_input,
                        "items": items,
                    },
                    indent=2,
                    default=str,
                )
            )

        # stop before launching anything further if this run tipped us over
        self._check_budget()
        return items

    @staticmethod
    def sleep(seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)
