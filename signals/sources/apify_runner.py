"""Thin, reusable wrapper around the Apify client.

Every retailer review actor is called the same way: build an input dict, run the
actor, iterate the dataset, optionally save the untouched items as raw JSON for
provenance (a habit worth keeping — auditability of every scraped figure). This
module knows nothing about specific retailers; the per-retailer specifics live
in apify_registry.py.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class ApifyError(RuntimeError):
    pass


def get_token(explicit: Optional[str] = None) -> str:
    token = explicit or os.environ.get("APIFY_TOKEN") or os.environ.get("APIFY_API_TOKEN")
    if not token:
        raise ApifyError(
            "no Apify token — set APIFY_TOKEN in the environment (or apify.token in config)"
        )
    return token


class ApifyRunner:
    def __init__(self, token: Optional[str] = None, raw_dir: Optional[Path] = None):
        # Imported lazily so the package imports fine without apify-client installed
        from apify_client import ApifyClient

        self.client = ApifyClient(get_token(token))
        self.raw_dir = Path(raw_dir) if raw_dir else None
        if self.raw_dir:
            self.raw_dir.mkdir(parents=True, exist_ok=True)

    def run_actor(
        self,
        actor: str,
        run_input: Dict[str, Any],
        raw_name: Optional[str] = None,
        timeout_secs: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Run an actor to completion and return the dataset items as dicts.

        Saves the raw items to raw_dir/<raw_name>.json when a raw_dir + name are
        set. Never raises for empty output — returns [] so one dead keyword does
        not sink the whole run; only genuine client/actor errors propagate.
        """
        try:
            run = self.client.actor(actor).call(
                run_input=run_input, timeout_secs=timeout_secs
            )
        except Exception as exc:  # noqa: BLE001
            raise ApifyError(f"actor {actor} failed to start/run: {exc}") from exc

        if not run:
            return []
        items: List[Dict[str, Any]] = list(
            self.client.dataset(run["defaultDatasetId"]).iterate_items()
        )

        if self.raw_dir and raw_name:
            safe = "".join(c if (c.isalnum() or c in "._-") else "_" for c in raw_name)
            (self.raw_dir / f"{safe}.json").write_text(
                json.dumps(
                    {
                        "actor": actor,
                        "run_id": run.get("id"),
                        "usage_total_usd": run.get("usageTotalUsd"),
                        "input": run_input,
                        "items": items,
                    },
                    indent=2,
                    default=str,
                )
            )
        return items

    @staticmethod
    def sleep(seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)
