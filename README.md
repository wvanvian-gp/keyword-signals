# keyword-signals

Keyword-driven weak-signal collection for Beiersdorf early innovation. Give a set
of **keywords** (routed per source), enable the **sources** you want, and this
pipeline collects each one and lands normalized rows in a configurable **sink**.

```
keywords (routed) ──► [ sources ] ──► normalized rows ──► [ sink ]
                       google_trends                       snowflake
                       youtube                              local_parquet
                       reviews (Sephora, Ulta, iHerb, …)
```

Everything about a run lives in one YAML config. Keywords are maintained in
`keywords/` and auto-routed to the right collector (see `keywords/README.md`).

## Quick start (developers)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# secrets — copy and fill in your Apify token
cp .env.example .env   # or create .env with: export APIFY_TOKEN="..."
set -a; source .env; set +a
```

### Quick sample run — a few keywords through every source

The fastest way to give the pipeline a spin. Unlike the smoke test (which routes
a *different* keyword list to each source), this sends **one shared list** —
`run.keywords` in `config/config.sample.yaml` — through Trends, YouTube, and
reviews. Edit that list to test whatever you like (keep them product-findable so
the reviews source can resolve them to products).

`run_sample.sh` loads `.env` for you and defaults to the safe dry-run:

```bash
./run_sample.sh          # dry preview (plan) — no network, no cost
./run_sample.sh run      # collect for real (free Trends/YouTube + a few cents Apify)
```

Output lands in `data/out/*.parquet` — view it with `view_parquet.py` (see [Output](#output)).

### 1. Smoke test (~5 min, ~$0.01)

Proves all three sources work end-to-end. Output goes to `data/out/*.parquet`.

```bash
.venv/bin/python -m signals.cli plan  --config config/config.smoke.yaml   # dry preview
.venv/bin/python -m signals.cli run   --config config/config.smoke.yaml   # collect
```

Expect ~700 Trends rows, ~5–8 YouTube rows, ~90 Sephora review rows. Check
`data/runs/<run_id>/run_summary.json`.

### 2. Full US overnight run (~5–9 h, ≤ $60 Apify)

Pre-built config with **928 routed keywords** (162 Trends, 641 YouTube, 125
Reviews). Free `pytrends` + `yt-dlp`; reviews capped at **$20/retailer, $60
total** (Sephora, Ulta, iHerb).

```bash
.venv/bin/python -m signals.cli run --config config/config.overnight.yaml
```

### 3. Amazon reviews (separate, ~2–5 h, ≤ $20)

Same 125 review keywords, Amazon only — run independently of overnight:

```bash
.venv/bin/python -m signals.cli run --config config/config.amazon.yaml
```

### 4. Snowflake sink (production)

All generated configs default to `local_parquet`. For production, copy
`config/config.example.yaml` and set:

```yaml
sink:
  type: snowflake
  snowflake:
    connection: haleon
    database: TENANT_HALEON
    schema: KEYWORD_SIGNALS
    write_mode: append
```

```bash
export SNOWFLAKE_PASSWORD=...
export SNOWFLAKE_PASSCODE=...    # 6-digit TOTP if MFA is on
.venv/bin/python -m signals.cli run --config config/config.yaml
```

Tables land as `TENANT_HALEON.KEYWORD_SIGNALS.SIGNALS_<source>`.

## CLI reference

```bash
python -m signals.cli plan      --config <yaml>    # dry preview, no network
python -m signals.cli run       --config <yaml>    # collect + load to sink
python -m signals.cli sources                       # list registered sources
python -m signals.cli retailers                     # list retailer recipes
python -m signals.cli prune     [--apply]           # retire 0-hit keywords
```

## Keyword library

| File | Purpose |
|------|---------|
| `keywords/generate_weak_signal_keywords.py` | Source of truth — edit sets here |
| `keywords/additions.json` | Add keywords without touching Python |
| `keywords/denylist.json` | Retired keywords (written by `prune --apply`) |
| `keywords/export_run_lists.py` | Regenerates run lists + overnight/amazon configs |

Regenerate after editing keywords:

```bash
python keywords/generate_weak_signal_keywords.py
python keywords/export_run_lists.py
```

This updates `keywords/run_lists/*.txt`, `config/config.overnight.yaml`, and
`config/config.amazon.yaml`.

## What each source does

| Source | Grain | Keywords | Cost |
|--------|-------|----------|------|
| `google_trends` | monthly interest index 0–100 | 162 routed (short/emerging) | free (`pytrends`) |
| `youtube` | video metadata + comments | 641 routed (behavioral phrases) | free (`yt-dlp`) |
| `reviews` | product reviews | 125 routed (product-findable) | Apify, budget-capped |

Keywords are **routed per source** — do not send all 1,002 library terms to
reviews (long behavioral phrases won't match products and waste Apify spend).

Science (44) and regional (30) keywords are in the library but collected by
downstream pipelines outside this repo.

## Output

- **Sink:** `data/out/<source>.parquet` (local) or Snowflake tables.
- **Run artifacts:** `data/runs/<run_id>/run_summary.json`, `raw/**` (Apify payloads).
- **Schema:** `source, keyword, geo, entity, metric, value, unit, period,
  collected_at, run_id` plus source-specific columns — see `signals/schema.py`.
- **Viewing parquet:** parquet is binary, so use the bundled viewer:

  ```bash
  .venv/bin/python view_parquet.py                    # summarize every file in data/out/
  .venv/bin/python view_parquet.py reviews            # one source in detail (bare name ok)
  .venv/bin/python view_parquet.py reviews --rows 25  # more rows
  .venv/bin/python view_parquet.py reviews --csv reviews.csv   # export for a spreadsheet
  ```

## Config files

| Config | Use |
|--------|-----|
| `config/config.sample.yaml` | Quick ad-hoc test — same few keywords through all sources (`./run_sample.sh`) |
| `config/config.smoke.yaml` | End-to-end dev test (~5 min) |
| `config/config.overnight.yaml` | Full US run (auto-generated) |
| `config/config.amazon.yaml` | Amazon-only reviews (auto-generated) |
| `config/config.example.yaml` | Template for custom / Snowflake runs |

See `RUNBOOK.md` for the full operational procedure and `docs/SOURCES.md` for
retailer actor details.
