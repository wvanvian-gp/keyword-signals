# RUNBOOK — keyword-signals

End-to-end procedure to run the pipeline.

## 1. Install

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 2. Credentials (env, never in YAML)

```bash
cp .env.example .env          # fill in APIFY_TOKEN
set -a; source .env; set +a
```

| Variable | Required for |
|----------|--------------|
| `APIFY_TOKEN` | `reviews` source |
| `SNOWFLAKE_PASSWORD` | Snowflake sink only |
| `SNOWFLAKE_PASSCODE` | Snowflake MFA (6-digit TOTP) |

Snowflake connection details (account/user/role/warehouse) come from the named
entry in `~/.snowflake/connections.toml` (default entry: `haleon`).

## 3. Pick a config

| Config | When to use | Runtime | Apify spend |
|--------|-------------|---------|-------------|
| `config/config.smoke.yaml` | First-time dev setup / CI smoke | ~5 min | ~$0.01 |
| `config/config.overnight.yaml` | Full US collection | ~5–9 h | ≤ $60 |
| `config/config.amazon.yaml` | Amazon reviews only | ~2–5 h | ≤ $20 |
| `config/config.example.yaml` | Custom run / Snowflake | varies | varies |

Generated configs (`smoke`, `overnight`, `amazon`) write to **local parquet**
(`data/out/`). Switch to Snowflake in `config.example.yaml` for production.

## 4. Dry-run the plan (no network calls)

```bash
.venv/bin/python -m signals.cli plan --config config/config.smoke.yaml
```

Shows enabled sources, sink target, per-source keyword counts, and how each
retailer is driven (keyword, keyword-via-discovery, or seed_urls).

## 5. Run

```bash
.venv/bin/python -m signals.cli run --config config/config.smoke.yaml
```

Replace the config path for overnight or amazon runs.

### Smoke test (recommended first)

```bash
set -a; source .env; set +a
.venv/bin/python -m signals.cli run --config config/config.smoke.yaml
```

Expect (approximate):

| source        | rows   | notes                                             |
|---------------|--------|---------------------------------------------------|
| google_trends | ~700   | free `pytrends`; 429 → auto cooldown → resumes     |
| youtube       | ~5–8   | free `yt-dlp`; yield varies with YouTube anti-bot  |
| reviews       | ~90    | Sephora via Apify, spend ≈ $0.004                 |

Inspect results:

```bash
cat data/runs/<run_id>/run_summary.json
python -c "import pandas as pd; print(pd.read_parquet('data/out/reviews.parquet').head())"
```

### Full overnight run

```bash
.venv/bin/python -m signals.cli run --config config/config.overnight.yaml
```

928 routed keywords: 162 Trends + 641 YouTube + 125 Reviews (Sephora, Ulta,
iHerb). Reviews capped at $20/retailer ($60 total). Google Trends uses free
`pytrends` with anti-blocking (adaptive pacing, circuit breaker, resumable
progress via `state_path`).

### Amazon (separate)

```bash
.venv/bin/python -m signals.cli run --config config/config.amazon.yaml
```

## 6. Keyword library maintenance

Regenerate after editing keyword sets or `keywords/additions.json`:

```bash
python keywords/generate_weak_signal_keywords.py
python keywords/export_run_lists.py
```

This refreshes `keywords/run_lists/*.txt`, `config/config.overnight.yaml`, and
`config/config.amazon.yaml`.

After several runs, retire keywords that consistently return no data:

```bash
# dry-run — shows candidates
.venv/bin/python -m signals.cli prune --min-runs 3

# apply — writes keywords/denylist.json and regenerates library
.venv/bin/python -m signals.cli prune --min-runs 3 --apply
```

## 7. Outputs

- **Local parquet:** `data/out/<source>.parquet`
- **Run dir:** `data/runs/<run_id>/run_summary.json`, `raw/**`
- **Snowflake:** `TENANT_HALEON.KEYWORD_SIGNALS.SIGNALS_<source>` (`write_mode:
  append` accumulates history; dedup on `run_id`)

## 8. Recurring / scheduled runs

Any scheduler (cron, Airflow, GitHub Actions) can call:

```bash
set -a; source /path/to/.env; set +a
python -m signals.cli run --config config/config.overnight.yaml
```

Use `write_mode: append` in the Snowflake sink to accumulate history.

## Troubleshooting

- `no Apify token` → `set -a; source .env; set +a`
- Snowflake MFA in a non-interactive job → set `SNOWFLAKE_PASSCODE`
- Discovery retailer collected 0 rows → widen `max_products`, adjust
  `discover_country`, or pin `seed_urls`
- One source erroring does not stop the others → check `run_summary.json`

## Known integration notes

- **YouTube yield is IP-sensitive.** `yt-dlp` may skip videos with
  `The page needs to be reloaded` (YouTube SABR / anti-bot). Worse from
  datacenter IPs; better on residential machines.
- **Apify actor schemas drift.** Current state:
  - **Sephora** — working (`reviews_per_url=True`, one product per actor run)
  - **iHerb** — needs a discovery hop (`startUrls` required); may fail until fixed
  - **Ulta** — smoke-test before relying on it in overnight runs
- Review field mapping accepts camelCase and snake_case actor output — see
  `_map_generic` in `signals/sources/apify_registry.py`

