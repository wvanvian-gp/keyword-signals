# Data sources — research & recommendations

The actor choices below are encoded as defaults in
`signals/sources/apify_registry.py`; override any `actor` or `options` per run in
config. Researched against the Apify store (2026); verify pricing/inputs in the
store before a large paid run.

## Search & video (no Apify, no API key)

| Source | Method | Notes |
|---|---|---|
| Google Trends | `pytrends` (default) or Apify actor `khadinakbar/google-trends-scraper` | Monthly 0-100 within-geo interest index; Apify also returns related/rising queries. Set `sources.google_trends.backend: apify` and `token: ${APIFY_TOKEN}`. |
| YouTube | `yt-dlp` | Search → metadata → comments + transcripts for top videos by views. Free; best-effort transcripts (auto-captions). Managed alternative: `blackfalcondata/youtube-data-scraper` (transcripts need US residential proxy). |

## Product reviews (Apify)

| Retailer | Actor (default) | Input mode | Notes / cost signal |
|---|---|---|---|
| Amazon | `junglee/amazon-crawler` → `junglee/amazon-reviews-scraper` | keyword (2-hop) | Crawler resolves keyword→ASIN/URL, reviews scraper pulls reviews. Pay per result. |
| Sephora | `apify/google-search-scraper` → `shahidirfan/sephora-reviews-scraper` | keyword (SERP discovery) | SERP finds `sephora.com/product/` URLs, then reviews. Alt with demographics: `sian.agency/best-sephora-product-information-extractor`. |
| Ulta | `apify/google-search-scraper` → `getdataforme/ulta-reviews-actor` | keyword (SERP discovery) | SERP finds `ulta.com/p/` URLs. Reviews need `useApifyProxy` (RESIDENTIAL). Alt: `buseta/ulta-advanced-scraper` (search + reviews in one). |
| Boots | `datasaurus/boots` | keyword (search URL) | One actor: search URL + `scrape_reviews=true` → individual reviews + Q&A. UK/IE. |
| iHerb | `vaunted/iherb-scraper` | keyword | `mode=reviews`, `searchKeywords`, `countryCode` (24+ countries). All-in-one. Alt: `shahidirfan/iherb-reviews-scraper` (URL/ID). |
| Douglas | `sian.agency/douglas-product-scraper` | keyword | Douglas.de search. Gives star rating + review **count** per product; for individual review **text** pair with the JSON-LD extractor on product URLs. |
| Rossmann | `trev0n/rossmann-scraper` | keyword | `.pl/.de/.hu/.com.tr`; use native-language terms. Product-level ratings/counts. Alt: `studio-amba/rossmann-scraper`. |
| Lookfantastic | `apify/google-search-scraper` → `stealth_mode/lookfantastic-reviews-scraper` | keyword (SERP discovery) | SERP finds `lookfantastic.*/*.html` product pages. Verify exact reviews actor id/input in store before first run. |
| Cult Beauty | `apify/google-search-scraper` → `tom2turnt/review-extractor` | keyword (SERP discovery) | SERP finds `cultbeauty.*/*.html` pages; Bazaarvoice-backed, so the generic schema.org/JSON-LD extractor returns aggregate + individual reviews. Alt: parse.bot Cult Beauty API. |
| dm | `apify/google-search-scraper` → `tom2turnt/review-extractor` | keyword (SERP discovery) | SERP finds `dm.de/...-p<digits>.html` pages; generic JSON-LD extractor. Swap in a dedicated actor when available. |

### How keywords reach each retailer

- **Keyword-native** (single actor accepts a search term): Boots, iHerb, Douglas,
  Rossmann.
- **Keyword via discovery hop** (`discover_actor` → product URLs → reviews actor):
  Amazon (Amazon crawler) and Sephora, Ulta, Lookfantastic, Cult Beauty, dm (all
  via `apify/google-search-scraper`, scoped with `site:<domain>` and filtered to
  each retailer's product-URL pattern).

The SERP discovery is heuristic: it keeps organic-result URLs matching a
per-retailer pattern (tunable via `discover_pattern`), capped at `max_products`
(default 15) from the first `discover_results` (default 20) hits. For precise
control, pin `sources.reviews.seed_urls.<retailer>` — seed URLs skip discovery
entirely.

## Provenance

Every Apify call's raw items are saved to
`data/runs/<run_id>/raw/reviews/<retailer>_<keyword>.json` (run id, usage cost,
input, items) so any landed figure is auditable and replayable.

## Direct scraping (alternative to Apify)

Where an Apify actor is missing/expensive, the same `Source` interface can wrap a
direct scraper (requests/Playwright). Bazaarvoice-backed sites (Sephora, Ulta,
Boots, Cult Beauty, Lookfantastic) expose a review API that can be called
directly per product ID; dm/Rossmann/Douglas render reviews server-side or via
schema.org JSON-LD. Keep direct scrapers behind the same normalized schema so the
sink and downstream analysis are unaffected.
