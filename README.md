# keyword-signals

Give a set of **keywords** (and optionally geographies), enable the **sources**
you want, and this pipeline collects each one and lands the results in a
configurable **sink** — Snowflake (Haleon by default) now, local parquet for
dev/offline, and easy to add more.

```
keywords + geos ──► [ sources ] ──► normalized rows ──► [ sink ]
                     google_trends                       snowflake
                     youtube                              local_parquet
                     reviews (Amazon, Sephora, Ulta,
                              Boots, dm, Rossmann,
                              Douglas, Lookfantastic,
                              Cult Beauty, iHerb)
```

Everything about a run lives in one YAML config, so a run is reproducible from
its config plus the credentials in your environment.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

cp config/config.example.yaml config/config.yaml   # then edit keywords/sources/sink

# credentials (only for the sources/sinks you use)
export APIFY_TOKEN=...                # reviews (Apify actors)
export SNOWFLAKE_PASSWORD=...         # snowflake sink
export SNOWFLAKE_PASSCODE=...         # snowflake TOTP MFA (6-digit)

.venv/bin/python -m signals.cli plan --config config/config.yaml   # dry preview, no calls
.venv/bin/python -m signals.cli run  --config config/config.yaml   # collect + load
```

Helpful commands:

```bash
python -m signals.cli sources     # list registered sources
python -m signals.cli retailers   # list retailer review recipes (actor + mode)
```

## What each source does

| Source | Grain | Keyword-driven? | Needs |
|---|---|---|---|
| `google_trends` | monthly search interest, 0-100 within-geo index | yes | nothing (unofficial) |
| `youtube` | video metadata + comments + transcripts (via yt-dlp) | yes | nothing (no API key) |
| `reviews` | product reviews across 10 retailers | keyword or product-URL (per retailer) | `APIFY_TOKEN` |

For the review retailers, keyword-native ones (Amazon, Boots, iHerb, Douglas,
Rossmann) run straight from your keyword list; URL-only ones (Sephora, Ulta,
Lookfantastic, Cult Beauty, dm) need product URLs under
`sources.reviews.seed_urls.<retailer>`. See `docs/SOURCES.md` for the chosen
actor, input mode, and cost per retailer.

## Output

- Every run writes a durable local copy to `data/runs/<run_id>/` (per-source
  parquet + raw JSON per Apify call + `run_summary.json`).
- The configured sink receives one table per source (`google_trends`,
  `youtube`, `reviews`), prefixed (default `SIGNALS_`) in Snowflake.
- All sources share one [normalized schema](signals/schema.py):
  `source, keyword, geo, entity, metric, value, unit, period, collected_at,
  run_id` plus source-specific columns.

## Extending

- **New source**: subclass `signals.sources.base.Source`, implement `collect()`,
  register it in `signals/sources/__init__.py`.
- **New retailer**: add a `Retailer` recipe in
  `signals/sources/apify_registry.py` (actor + input builder + field map).
- **New sink**: subclass `signals.sinks.base.Sink`, register in
  `signals/sinks/__init__.py`.

See `RUNBOOK.md` for the full operational procedure and `docs/SOURCES.md` for the
data-source research.
