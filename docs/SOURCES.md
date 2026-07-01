# Data sources — research & recommendations

The actor choices below are encoded as defaults in
`signals/sources/apify_registry.py`; override any `actor` or `options` per run in
config. Researched against the Apify store (2026); verify pricing/inputs in the
store before a large paid run.

## Search & video (no Apify, no API key)

| Source | Method | Notes |
|---|---|---|
| Google Trends | `pytrends` (unofficial) | Monthly 0-100 within-geo interest index. Rate-limited — the source paces + backs off and resolves keywords to language-agnostic topics. |
| YouTube | `yt-dlp` | Search → metadata → comments + transcripts for top videos by views. Free; best-effort transcripts (auto-captions). Managed alternative: `blackfalcondata/youtube-data-scraper` (transcripts need US residential proxy). |

## Product reviews (Apify)

| Retailer | Actor (default) | Input mode | Notes / cost signal |
|---|---|---|---|
| Amazon | `junglee/amazon-crawler` → `junglee/amazon-reviews-scraper` | keyword (2-hop) | Crawler resolves keyword→ASIN/URL, reviews scraper pulls reviews. Pay per result. |
| Sephora | `shahidirfan/sephora-reviews-scraper` | product URL/ID | Rich review fields. Alt with demographics (skin type/age): `sian.agency/best-sephora-product-information-extractor`. |
| Ulta | `getdataforme/ulta-reviews-actor` | product URL | Needs `useApifyProxy` (RESIDENTIAL recommended). Alt: `buseta/ulta-advanced-scraper` (search + reviews in one). |
| Boots | `datasaurus/boots` | keyword (search URL) | One actor: search URL + `scrape_reviews=true` → individual reviews + Q&A. UK/IE. |
| iHerb | `vaunted/iherb-scraper` | keyword | `mode=reviews`, `searchKeywords`, `countryCode` (24+ countries). All-in-one. Alt: `shahidirfan/iherb-reviews-scraper` (URL/ID). |
| Douglas | `sian.agency/douglas-product-scraper` | keyword | Douglas.de search. Gives star rating + review **count** per product; for individual review **text** pair with the JSON-LD extractor on product URLs. |
| Rossmann | `trev0n/rossmann-scraper` | keyword | `.pl/.de/.hu/.com.tr`; use native-language terms. Product-level ratings/counts. Alt: `studio-amba/rossmann-scraper`. |
| Lookfantastic | `stealth_mode/lookfantastic-reviews-scraper` | product URL | Verify exact actor id/input in store before first run. |
| Cult Beauty | `tom2turnt/review-extractor` | product URL | No dedicated actor; Cult Beauty uses Bazaarvoice, so the generic schema.org/JSON-LD extractor returns aggregate + individual reviews. Alt: parse.bot Cult Beauty API. |
| dm | `tom2turnt/review-extractor` | product URL | No dedicated dm reviews actor found; generic JSON-LD extractor on dm product URLs. Swap in a dedicated actor when available. |

### Keyword-native vs URL-only

- **Keyword-native** (run straight from `run.keywords`): Amazon, Boots, iHerb,
  Douglas, Rossmann.
- **URL-only** (need `sources.reviews.seed_urls.<retailer>`): Sephora, Ulta,
  Lookfantastic, Cult Beauty, dm.

To make the URL-only retailers keyword-driven end-to-end, add a discovery hop
(keyword → product URLs) in the retailer recipe (`discover_actor` /
`discover_input` / `discover_extract`) — Amazon already demonstrates the 2-hop
pattern. Candidate discovery actors: Boots/Douglas/Rossmann catalog scrapers, a
retailer search actor, or Google/site search.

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
