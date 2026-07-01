"""Per-retailer Apify recipes for product reviews.

Each entry encodes the researched best-fit actor plus how to drive it. Two
collection shapes are supported:

  * ``keyword`` retailers  — the actor accepts a search term and returns reviews
    (or products with reviews) directly. Fully automatic from a keyword list.
  * ``product_url`` retailers — the review actor needs specific product URLs/IDs.
    We either (a) run a discovery actor first (keyword -> product refs) when one
    is configured, or (b) use seed product URLs supplied in config under
    ``sources.reviews.seed_urls.<retailer>``.

Everything here is data + small builder/mapper functions, so adding a retailer
(or swapping an actor) is a local edit — no orchestration changes. Actor IDs and
input field names reflect the Apify store as researched; override any of them per
run via ``sources.reviews.retailers.<name>.{actor,options}`` in config.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


def _first(item: Dict[str, Any], *keys, default=None):
    for k in keys:
        v = item.get(k)
        if v not in (None, "", []):
            return v
    return default


@dataclass
class Retailer:
    name: str
    input_mode: str                                  # "keyword" | "product_url"
    reviews_actor: str
    reviews_input: Callable[[List[str], Optional[str], Dict[str, Any]], Dict[str, Any]]
    map_review: Callable[[Dict[str, Any]], Dict[str, Any]]
    # optional discovery hop (keyword -> product refs) for product_url retailers
    discover_actor: Optional[str] = None
    discover_input: Optional[Callable[[str, Optional[str], Dict[str, Any]], Dict[str, Any]]] = None
    discover_extract: Optional[Callable[[List[Dict[str, Any]], Dict[str, Any]], List[str]]] = None
    default_options: Dict[str, Any] = field(default_factory=dict)
    # some review actors accept only ONE product URL per run — iterate URLs if so
    reviews_per_url: bool = False
    notes: str = ""


def _proxy(opts: Dict[str, Any], default_residential: bool = False) -> Dict[str, Any]:
    if "proxyConfiguration" in opts:
        return opts["proxyConfiguration"]
    cfg: Dict[str, Any] = {"useApifyProxy": True}
    if default_residential or opts.get("residential"):
        cfg["apifyProxyGroups"] = ["RESIDENTIAL"]
    return cfg


# ---- keyword -> product-URL discovery via Google SERP -------------------------
# Retailers with no keyword-search review actor become keyword-driven with a
# generic discovery hop: search "<keyword> site:<domain>" on Google, keep the
# organic-result URLs that match the retailer's product-page pattern, then hand
# those URLs to the retailer's own review actor. The URL patterns are heuristic
# best-guesses — tune per retailer via ``discover_pattern`` / ``discover_site``
# in ``sources.reviews.retailers.<name>.options`` if a site changes its layout.

GOOGLE_SEARCH_ACTOR = "apify/google-search-scraper"


def _serp_discover_input(site: str):
    """Build Google-search input for one keyword, scoped to a retailer domain."""
    def _fn(kw: str, geo: Optional[str], o: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "queries": f"{kw} site:{o.get('discover_site', site)}",
            "resultsPerPage": int(o.get("discover_results", 20)),
            "maxPagesPerQuery": int(o.get("discover_pages", 1)),
            "countryCode": (o.get("discover_country") or geo or "").lower(),
        }
    return _fn


def _serp_discover_extract(default_pattern: str):
    """Extract product URLs from Google-search output, filtered by URL pattern."""
    def _fn(items: List[Dict[str, Any]], o: Dict[str, Any]) -> List[str]:
        o = o or {}
        rx = re.compile(o.get("discover_pattern", default_pattern), re.IGNORECASE)
        limit = int(o.get("max_products", 15))
        urls: List[str] = []
        seen = set()
        for page in items or []:
            for res in (page.get("organicResults") or []):
                u = res.get("url")
                if u and rx.search(u) and u not in seen:
                    seen.add(u)
                    urls.append(u)
                    if len(urls) >= limit:
                        return urls
        return urls
    return _fn


# ---- normalized review mappers ------------------------------------------------
# Each returns the review-specific fields; reviews.py wraps these into a Record
# with source/keyword/geo/run_id/collected_at.

def _map_generic(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "entity": _first(item, "productTitle", "product_title", "product_name", "productName", "title", "product"),
        "value": _first(item, "rating", "reviewRating", "stars", "score"),
        "unit": "review_star_rating",
        "period": _first(item, "date", "submissionTime", "submission_time", "publishdate", "reviewDate", "SubmissionTime"),
        "extra": {
            "review_title": _first(item, "reviewTitle", "title", "headline", "Title"),
            "review_text": _first(item, "text", "reviewText", "review_text", "body", "comments", "ReviewText", "review"),
            "author": _first(item, "author", "nickname", "reviewerName", "reviewer_name", "userNickname", "UserNickname"),
            "verified_purchase": _first(item, "verified", "verifiedPurchase", "isVerified", "is_recommended"),
            "helpful_count": _first(item, "helpful", "helpfulness", "helpfulVotes", "helpful_votes", "positiveFeedback"),
            "product_url": _first(item, "productUrl", "url", "inputUrl", "product_url"),
            "product_id": _first(item, "productId", "product_id", "asin", "skuId", "sku", "Id"),
            "location": _first(item, "location", "country"),
        },
    }


def _map_amazon(item: Dict[str, Any]) -> Dict[str, Any]:
    m = _map_generic(item)
    m["extra"]["product_id"] = _first(item, "asin", "productAsin")
    m["value"] = _first(item, "ratingScore", "rating", "stars")
    m["extra"]["review_text"] = _first(item, "reviewDescription", "text", "reviewText")
    return m


# ---- input builders -----------------------------------------------------------

def _reg() -> Dict[str, Retailer]:
    R: Dict[str, Retailer] = {}

    # Amazon — 2-hop: crawler (keyword->products+asin) then reviews scraper.
    R["amazon"] = Retailer(
        name="amazon",
        input_mode="keyword",
        discover_actor="junglee/amazon-crawler",
        discover_input=lambda kw, geo, o: {
            "categoryOrProductUrls": [{"url": f"https://www.amazon.{o.get('domain', 'com')}/s?k={kw.replace(' ', '+')}"}],
            "maxItemsPerStartUrl": o.get("max_products", 20),
            "maxOffers": 0, "scrapeProductDetails": True,
        },
        discover_extract=lambda items, o: [it.get("url") for it in items if it.get("url")],
        reviews_actor="junglee/amazon-reviews-scraper",
        reviews_input=lambda urls, geo, o: {
            "productUrls": [{"url": u} for u in urls],
            "maxReviews": o.get("max_reviews", 50),
        },
        map_review=_map_amazon,
        default_options={"domain": "com", "max_products": 20, "max_reviews": 50},
        notes="Two-hop: junglee/amazon-crawler -> junglee/amazon-reviews-scraper.",
    )

    # Sephora — keyword-driven via Google-SERP discovery, then reviews by URL.
    R["sephora"] = Retailer(
        name="sephora",
        input_mode="keyword",
        discover_actor=GOOGLE_SEARCH_ACTOR,
        discover_input=_serp_discover_input("sephora.com"),
        discover_extract=_serp_discover_extract(r"sephora\.com/product/"),
        reviews_actor="shahidirfan/sephora-reviews-scraper",
        # actor input schema (verified): productUrl (single), results_wanted,
        # max_pages, sort, proxyConfiguration. One product per run -> per-URL.
        reviews_per_url=True,
        reviews_input=lambda urls, geo, o: {
            "productUrl": urls[0] if urls else None,
            "results_wanted": o.get("max_reviews", 100),
            "max_pages": o.get("max_pages", 10),
            "proxyConfiguration": _proxy(o),
        },
        map_review=_map_generic,
        default_options={"max_reviews": 100},
        notes="Google-SERP discovery (site:sephora.com, /product/ URLs) -> "
              "shahidirfan/sephora-reviews-scraper. Supply seed_urls to skip discovery. "
              "Alt: sian.agency/best-sephora-product-information-extractor (adds demographics).",
    )

    # Ulta — keyword-driven via Google-SERP discovery, then reviews by URL.
    R["ulta"] = Retailer(
        name="ulta",
        input_mode="keyword",
        discover_actor=GOOGLE_SEARCH_ACTOR,
        discover_input=_serp_discover_input("ulta.com"),
        discover_extract=_serp_discover_extract(r"ulta\.com/p/"),
        reviews_actor="getdataforme/ulta-reviews-actor",
        reviews_input=lambda urls, geo, o: {
            "urls": urls, "itemLimit": o.get("max_reviews", 100),
            "proxyConfiguration": _proxy(o, default_residential=True),
        },
        map_review=_map_generic,
        default_options={"max_reviews": 100},
        notes="Google-SERP discovery (site:ulta.com, /p/ URLs) -> getdataforme/ulta-reviews-actor. "
              "Supply seed_urls to skip discovery. Alt: buseta/ulta-advanced-scraper (search + reviews).",
    )

    # Boots — one actor takes a search URL and returns products WITH reviews.
    R["boots"] = Retailer(
        name="boots",
        input_mode="keyword",
        reviews_actor="datasaurus/boots",
        reviews_input=lambda kws, geo, o: {
            "startUrls": [{"url": f"https://www.boots.com/sitesearch?searchTerm={k.replace(' ', '%20')}"} for k in kws],
            "scrape_reviews": True,
            "scrape_product_page": True,
            "max_products_per_category": o.get("max_products", 20),
        },
        map_review=_map_generic,
        default_options={"max_products": 20},
        notes="Keyword via site search URL; scrape_reviews=True returns individual reviews + Q&A.",
    )

    # iHerb — all-in-one actor, reviews mode accepts searchKeywords.
    R["iherb"] = Retailer(
        name="iherb",
        input_mode="keyword",
        reviews_actor="vaunted/iherb-scraper",
        reviews_input=lambda kws, geo, o: {
            "mode": "reviews",
            "searchKeywords": " ".join(kws) if o.get("join_keywords") else kws[0],
            "maxItems": o.get("max_products", 20),
            "maxReviewsPerProduct": o.get("max_reviews", 100),
            "countryCode": (geo or o.get("country", "US")),
        },
        map_review=_map_generic,
        default_options={"max_products": 20, "max_reviews": 100, "country": "US"},
        notes="mode=reviews with searchKeywords; supports 24+ country codes.",
    )

    # Douglas — keyword search; product-level rating + review count (+ details).
    R["douglas"] = Retailer(
        name="douglas",
        input_mode="keyword",
        reviews_actor="sian.agency/douglas-product-scraper",
        reviews_input=lambda kws, geo, o: {
            "search": kws[0], "maxItems": o.get("max_products", 48),
            "mode": o.get("mode", "detail"),
        },
        map_review=_map_generic,
        default_options={"max_products": 48, "mode": "detail"},
        notes="Douglas.de keyword search. Gives star rating + review count per product; "
              "for individual review text pair with tom2turnt/review-extractor on product URLs.",
    )

    # Rossmann — keyword search across .pl/.de/.hu/.com.tr; rating + review count.
    R["rossmann"] = Retailer(
        name="rossmann",
        input_mode="keyword",
        reviews_actor="trev0n/rossmann-scraper",
        reviews_input=lambda kws, geo, o: {
            "searchQuery": kws[0], "country": o.get("country", "de"),
            "maxResults": o.get("max_products", 100),
        },
        map_review=_map_generic,
        default_options={"country": "de", "max_products": 100},
        notes="Rossmann keyword search (native-language terms best). Product-level ratings/review counts.",
    )

    # Lookfantastic — keyword-driven via Google-SERP discovery, then reviews by URL.
    R["lookfantastic"] = Retailer(
        name="lookfantastic",
        input_mode="keyword",
        discover_actor=GOOGLE_SEARCH_ACTOR,
        discover_input=_serp_discover_input("lookfantastic.com"),
        discover_extract=_serp_discover_extract(r"lookfantastic\.[a-z.]+/.+\.html"),
        reviews_actor="stealth_mode/lookfantastic-reviews-scraper",
        reviews_input=lambda urls, geo, o: {
            "product_urls": urls, "max_results_per_product": o.get("max_reviews", 100),
            "proxyConfiguration": _proxy(o),
        },
        map_review=_map_generic,
        default_options={"max_reviews": 100},
        notes="Google-SERP discovery (site:lookfantastic.com, *.html product pages) -> "
              "stealth_mode/lookfantastic-reviews-scraper. Supply seed_urls to skip discovery. "
              "Verify actor id/input in Apify store before first run.",
    )

    # Cult Beauty — no clean dedicated actor; SERP discovery + JSON-LD/Bazaarvoice extractor.
    R["cultbeauty"] = Retailer(
        name="cultbeauty",
        input_mode="keyword",
        discover_actor=GOOGLE_SEARCH_ACTOR,
        discover_input=_serp_discover_input("cultbeauty.com"),
        discover_extract=_serp_discover_extract(r"cultbeauty\.[a-z.]+/.+\.html"),
        reviews_actor="tom2turnt/review-extractor",
        reviews_input=lambda urls, geo, o: {"startUrls": [{"url": u} for u in urls]},
        map_review=lambda item: {
            "entity": _first(item, "item_name"),
            "value": _first(item, "aggregate_rating"),
            "unit": "aggregate_star_rating",
            "period": None,
            "extra": {
                "aggregate_count": _first(item, "aggregate_count"),
                "reviews": item.get("reviews"),
                "product_url": _first(item, "url", "inputUrl"),
            },
        },
        default_options={},
        notes="Google-SERP discovery (site:cultbeauty.com, *.html product pages) -> generic "
              "schema.org/Bazaarvoice review extractor (Cult Beauty uses Bazaarvoice). Supply "
              "seed_urls to skip discovery. Alt: parse.bot Cult Beauty API. Emits aggregate + "
              "individual reviews[] per URL.",
    )

    # dm — no dedicated review actor found; SERP discovery + JSON-LD extractor.
    R["dm"] = Retailer(
        name="dm",
        input_mode="keyword",
        discover_actor=GOOGLE_SEARCH_ACTOR,
        discover_input=_serp_discover_input("dm.de"),
        discover_extract=_serp_discover_extract(r"dm\.de/.+-p\d+\.html"),
        reviews_actor="tom2turnt/review-extractor",
        reviews_input=lambda urls, geo, o: {"startUrls": [{"url": u} for u in urls]},
        map_review=lambda item: {
            "entity": _first(item, "item_name"),
            "value": _first(item, "aggregate_rating"),
            "unit": "aggregate_star_rating",
            "period": None,
            "extra": {
                "aggregate_count": _first(item, "aggregate_count"),
                "reviews": item.get("reviews"),
                "product_url": _first(item, "url", "inputUrl"),
            },
        },
        default_options={},
        notes="dm-drogerie: no dedicated Apify reviews actor found. Google-SERP discovery "
              "(site:dm.de, -p<digits>.html product pages) -> generic JSON-LD extractor. Supply "
              "seed_urls to skip discovery. Swap in a dedicated actor when one is available.",
    )

    return R


REGISTRY: Dict[str, Retailer] = _reg()

# Retailers you can drive end-to-end from a keyword list (some via a discovery hop).
KEYWORD_NATIVE = [name for name, r in REGISTRY.items() if r.input_mode == "keyword"]
# Retailers that reach products through a Google-SERP discovery hop (extra credits).
DISCOVERY_BASED = [name for name, r in REGISTRY.items() if r.discover_actor == GOOGLE_SEARCH_ACTOR]
# Retailers that still require seed_urls (no keyword path, no discovery). None by default.
URL_ONLY = [name for name, r in REGISTRY.items() if r.input_mode == "product_url" and not r.discover_actor]


def get_retailer(name: str) -> Retailer:
    if name not in REGISTRY:
        raise KeyError(f"unknown retailer '{name}'. Known: {sorted(REGISTRY)}")
    return REGISTRY[name]
