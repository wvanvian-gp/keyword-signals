# RUNBOOK — keyword-signals

End-to-end procedure to run the pipeline and land data in Snowflake.

## 1. Install

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 2. Configure

```bash
cp config/config.example.yaml config/config.yaml
```

Edit `config/config.yaml`:
- `run.keywords` — what to collect (required).
- `run.geos` — Trends geo codes / marketplace hints (e.g. `US, GB, DE`).
- `run.sources` — any of `google_trends`, `youtube`, `reviews`.
- `sources.reviews.retailers` — enable/override retailers (see
  `python -m signals.cli retailers`).
- `sources.reviews.seed_urls.<retailer>` — product URLs for URL-only retailers
  (Sephora, Ulta, Lookfantastic, Cult Beauty, dm).
- `sink` — `snowflake` (default) or `local_parquet`.

## 3. Credentials (env, never in YAML)

```bash
export APIFY_TOKEN=...            # reviews source
export SNOWFLAKE_PASSWORD=...     # snowflake sink
export SNOWFLAKE_PASSCODE=...     # snowflake TOTP MFA (6-digit, from authenticator)
```

Snowflake connection details (account/user/role/warehouse) come from the named
entry in `~/.snowflake/connections.toml` (default entry: `haleon`).

## 4. Dry-run the plan (no network calls)

```bash
.venv/bin/python -m signals.cli plan --config config/config.yaml
```

Confirms keywords, enabled sources, sink target, and flags any URL-only retailer
missing `seed_urls`.

## 5. Run

```bash
.venv/bin/python -m signals.cli run --config config/config.yaml
```

- Cheap first pass: set a small keyword list, `reviews` with only `amazon`, low
  `max_products`/`max_reviews`, and `sink.type: local_parquet` to validate output
  before spending on Apify or touching Snowflake.
- Google Trends is slow by design (rate limits). YouTube time scales with
  `top_n` × `max_comments`.

## 6. Outputs

- Local: `data/runs/<run_id>/tables/*.parquet`, `raw/**`, `run_summary.json`.
- Snowflake: `TENANT_HALEON.KEYWORD_SIGNALS.SIGNALS_<source>` (one table per
  source; `write_mode: replace` rebuilds, `append` adds rows — dedup on
  `run_id`).

## 7. Recurring / scheduled runs

Any scheduler (cron, Airflow, GitHub Actions) can call
`python -m signals.cli run --config <cfg>` with the env vars set. Use
`write_mode: append` to accumulate history; each row carries `run_id` and
`collected_at`.

## Troubleshooting

- `no Apify token` → export `APIFY_TOKEN`.
- Snowflake MFA prompt in a non-interactive job → set `SNOWFLAKE_PASSCODE` (or use
  a key-pair connection in `connections.toml`).
- A URL-only retailer collected 0 rows → it needs `seed_urls`; `plan` flags this.
- One source erroring does not stop the others; check `run_summary.json` and logs.
