# Weak-Signal Keyword Library

Behavior/novelty probes for Beiersdorf early-innovation weak-signal detection,
aligned to the Workflow-1 *Weak Signal Quality Gates* spec and the *Opportunity
Radar* qualification criteria. Keywords target **new** or **changing** consumer
behavior, tension, workaround, audience, combination, or language — not brand
pulse, category baselines, or competitor launches (which the downstream gates
discard).

**Current size:** 1,002 keywords · 29 categories · 0 duplicates · 100% tagged.

## The file you probably want

- **`keywords_list.json`** — the consolidated, human-readable list. Contains:
  - `primary_source_counts` — totals per source
  - `by_primary_source` — plain keyword arrays grouped by where they run
    (`trends`, `social`, `reviews`, `science`, `regional`)
  - `keywords` — flat array, one object per keyword with all tags

```json
{
  "keyword": "moisturizer sandwich retinol",
  "primary_source": "trends",
  "category": "face_derma_barrier_signals",
  "beiersdorf_category": "face_derma",
  "novelty_trigger": "tension",
  "signal_state": "weak_emerging",
  "words": 3
}
```

## All generated files

| File | What it is |
|---|---|
| `keywords_list.json` | Consolidated list grouped by source + flat with tags (start here) |
| `00_master_weak_signal_keywords.json` | Source-of-truth library: categories, sets, per-set metadata |
| `keyword_index.jsonl` | One JSON row per keyword (gate-ready, incl. `is_head_term`) |
| `run_lists/trends_us.txt` | 162 short, searchable terms → Google Trends (free pytrends) |
| `run_lists/social_us.txt` | 641 behavioral discourse phrases → YouTube/social |
| `run_lists/reviews_us.txt` | 125 product-findable seeds → retail review scraping |
| `run_lists/science.txt` | 44 mechanism/IP terms → PubMed/patents (not in US overnight) |
| `run_lists/regional.txt` | 30 diffusion terms (not in US overnight) |
| `baseline_suppression.json` | 36 mature category terms the Novelty gate should suppress |

## Source routing (why keywords are split)

Different sources resolve different keyword shapes. Long behavioral phrases
return nothing on Google Trends but are valuable on social; short product terms
find SKUs on retail but aren't weak signals themselves. Each keyword is routed:

- **trends** — short (≤3 words) / emerging-language / regulatory / tech terms; head terms demoted out.
- **social** — long behavioral/tension phrases (YouTube, Reddit, social).
- **reviews** — short, product-findable seeds (weak signal mined from review *text*).
- **science / regional** — mechanism/IP and pre-US diffusion (excluded from US overnight runs).

## Per-keyword tags (for downstream gates)

- `primary_source` — where it runs (routing above)
- `beiersdorf_category` — portfolio space (face_derma, sun_care, body_care, nutricosmetic, intimate_care, …)
- `novelty_trigger` — spec trigger probed (new_usage_occasion, new_workaround, new_audience, new_tension, new_combination, new_language)
- `signal_state` — `weak_emerging` | `emerging` | `mature` | `competitive_watch`

## Regenerating

Edit sets in `generate_weak_signal_keywords.py`, then:

```bash
python keywords/generate_weak_signal_keywords.py   # rebuild master JSON
python keywords/export_run_lists.py                # route + emit lists, configs, this list
```

`export_run_lists.py` also (re)writes the run configs:
`config/config.overnight.yaml` (Trends + YouTube + reviews, US, free pytrends)
and `config/config.amazon.yaml` (separate Amazon-only run, same review seeds).
