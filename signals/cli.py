"""Command-line entry point.

    keyword-signals run    --config config/config.yaml
    keyword-signals plan   --config config/config.yaml     # show what would run, no calls
    keyword-signals sources                                 # list registered sources
    keyword-signals retailers                               # list retailer recipes

Install with `pip install -e .` to get the `keyword-signals` command, or run
`python -m signals.cli ...`.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from .config import load_config, ConfigError


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )


def _cmd_run(args) -> int:
    from .orchestrator import run
    cfg = load_config(args.config)
    summary = run(cfg, run_root=args.run_root, also_local=not args.no_local_copy)
    print(json.dumps(summary, indent=2))
    errored = [s for s in summary["sources"].values() if s.get("status") == "error"]
    return 1 if errored else 0


def _cmd_plan(args) -> int:
    cfg = load_config(args.config)
    from .sources import REGISTRY as SRC
    from .sources import apify_registry as reg
    print(f"Run plan for {args.config}")
    print(f"  keywords ({len(cfg.keywords)}): {', '.join(cfg.keywords[:8])}"
          f"{' ...' if len(cfg.keywords) > 8 else ''}")
    print(f"  geos: {cfg.geos or ['WORLD']}")
    print(f"  sink: {cfg.sink_type} -> {cfg.sink_options}")
    print("  sources:")
    for name in cfg.sources:
        known = "ok" if name in SRC else "UNKNOWN"
        print(f"    - {name} [{known}]  options={cfg.options_for(name)}")
        if name == "reviews":
            opts = cfg.options_for(name)
            rs = opts.get("retailers") or reg.KEYWORD_NATIVE
            rs = list(rs.keys()) if isinstance(rs, dict) else rs
            for rn in rs:
                try:
                    r = reg.get_retailer(rn)
                    seed = (opts.get("seed_urls", {}) or {}).get(rn)
                    flag = "" if r.input_mode == "keyword" or seed else "  (NEEDS seed_urls!)"
                    print(f"        * {rn}: {r.input_mode} via {r.reviews_actor}{flag}")
                except KeyError as e:
                    print(f"        * {rn}: UNKNOWN — {e}")
    return 0


def _cmd_sources(_args) -> int:
    from .sources import REGISTRY
    for name in sorted(REGISTRY):
        print(name)
    return 0


def _cmd_retailers(_args) -> int:
    from .sources import apify_registry as reg
    print(f"{'retailer':<14} {'mode':<12} actor")
    for name, r in sorted(reg.REGISTRY.items()):
        print(f"{name:<14} {r.input_mode:<12} {r.reviews_actor}")
        if r.notes:
            print(f"{'':<14} {'':<12} - {r.notes}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="keyword-signals", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("run", help="collect all enabled sources and load to the sink")
    pr.add_argument("--config", required=True)
    pr.add_argument("--run-root", default="data/runs")
    pr.add_argument("--no-local-copy", action="store_true", help="skip the local parquet copy")
    pr.set_defaults(func=_cmd_run)

    pp = sub.add_parser("plan", help="show what would run (no network calls)")
    pp.add_argument("--config", required=True)
    pp.set_defaults(func=_cmd_plan)

    sub.add_parser("sources", help="list registered sources").set_defaults(func=_cmd_sources)
    sub.add_parser("retailers", help="list retailer recipes").set_defaults(func=_cmd_retailers)

    args = p.parse_args(argv)
    _setup_logging(args.verbose)
    try:
        return args.func(args)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
