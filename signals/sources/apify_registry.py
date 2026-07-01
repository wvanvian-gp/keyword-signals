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
    discover_extract: Optional[Callable[[List[Dict[str, Any]]], List[str]]] = None
    default_options: Dict[str, Any] = field(default_factory=dict)
    notes: str = ""


def _proxy(opts: Dict[str, Any], default_residential: bool = False) -> Dict[str, Any]:
    if "proxyConfiguration" in opts:
        return opts["proxyConfiguration"]
    cfg: Dict[str, Any] = {"useApifyProxy": True}
    if default_residential or opts.get("residential"):
        cfg["apifyProxyGroups"] = ["RESIDENTIAL"]
    return cfg


# ---- normalized review mappers ------------------------------------------------
# Each returns the review-specific fields; reviews.py wraps these into a Record
# with source/keyword/geo/run_id/collected_at.

def _map_generic(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "entity": _first(item, "productTitle", "product_name", "productName", "title", "product"),
        "value": _first(item, "rating", "reviewRating", "stars", "score"),
        "unit": "review_star_rating",
        "period": _first(item, "date", "submissionTime", "publishdate", "reviewDate", "SubmissionTime"),
        "extra": {
            "review_title": _first(item, "reviewTitle", "title", "headline", "Title"),
            "review_text": _first(item, "text", "reviewText", "body", "comments", "ReviewText", "review"),
            "author": _first(item, "author", "nickname", "reviewerName", "userNickname", "UserNickname"),
            "verified_purchase": _first(item, "verified", "verifiedPurchase", "isVerified"),
            "helpful_count": _first(item, "helpful", "helpfulness", "helpfulVotes", "positiveFeedback"),
            "product_url": _first(item, "productUrl", "url", "inputUrl", "product_url"),
            "product_id": _first(item, "productId", "asin", "skuId", "sku", "Id"),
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
        discover_extract=lambda items: [it.get("url") for it in items if it.get("url")],
        reviews_actor="junglee/amazon-reviews-scraper",
        reviews_input=lambda urls, geo, o: {
            "productUrls": [{"url": u} for u in urls],
            "maxReviews": o.get("max_reviews", 50),
        },
        map_review=_map_amazon,
        default_options={"domain": "com", "max_products": 20, "max_reviews": 50},
        notes="Two-hop: junglee/amazon-crawler -> junglee/amazon-reviews-scraper.",
    )

    # Sephora — review actor keyed by product URL/ID.
    R["sephora"] = Retailer(
        name="sephora",
        input_mode="product_url",
        reviews_actor="shahidirfan/sephora-reviews-scraper",
        reviews_input=lambda urls, geo, o: {
            "productUrl": urls[0] if len(urls) == 1 else None,
            "startUrls": [{"url": u} for u in urls] if len(urls) > 1 else None,
            "results_wanted": o.get("max_reviews", 100),
            "max_pages": o.get("max_pages", 10),
            "proxyConfiguration": _proxy(o),
        },
        map_review=_map_generic,
        default_options={"max_reviews": 100},
        notes="Reviews by product URL/ID. Alt: sian.agency/best-sephora-product-information-extractor (adds demographics).",
    )

    # Ulta — reviews by product URL.
    R["ulta"] = Retailer(
        name="ulta",
        input_mode="product_url",
        reviews_actor="getdataforme/ulta-reviews-actor",
        reviews_input=lambda urls, geo, o: {
            "urls": urls, "itemLimit": o.get("max_reviews", 100),
            "proxyConfiguration": _proxy(o, default_residential=True),
        },
        map_review=_map_generic,
        default_options={"max_reviews": 100},
        notes="Reviews by product URL. Alt: buseta/ulta-advanced-scraper (search + reviews in one).",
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

    # Lookfantastic — dedicated reviews scraper by product URL.
    R["lookfantastic"] = Retailer(
        name="lookfantastic",
        input_mode="product_url",
        reviews_actor="stealth_mode/lookfantastic-reviews-scraper",
        reviews_input=lambda urls, geo, o: {
            "product_urls": urls, "max_results_per_product": o.get("max_reviews", 100),
            "proxyConfiguration": _proxy(o),
        },
        map_review=_map_generic,
        default_options={"max_reviews": 100},
        notes="Reviews by product URL. Verify actor id/input in Apify store before first run.",
    )

    # Cult Beauty — no clean dedicated actor; use the JSON-LD/Bazaarvoice extractor.
    R["cultbeauty"] = Retailer(
        name="cultbeauty",
        input_mode="product_url",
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
        notes="Generic schema.org/Bazaarvoice review extractor (Cult Beauty uses Bazaarvoice). "
              "Alt: parse.bot Cult Beauty API. Emits aggregate + individual reviews[] per URL.",
    )

    # dm — no dedicated review actor found; JSON-LD extractor on product URLs.
    R["dm"] = Retailer(
        name="dm",
        input_mode="product_url",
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
        notes="dm-drogerie: no dedicated Apify reviews actor found; using the generic JSON-LD "
              "extractor on dm product URLs. Swap in a dedicated actor when one is available.",
    )

    return R


REGISTRY: Dict[str, Retailer] = _reg()

# Retailers you can drive end-to-end from a keyword list with no seed URLs.
KEYWORD_NATIVE = [name for name, r in REGISTRY.items() if r.input_mode == "keyword"]
# Retailers that need product URLs (seed_urls in config) unless discovery is added.
URL_ONLY = [name for name, r in REGISTRY.items() if r.input_mode == "product_url" and not r.discover_actor]


def get_retailer(name: str) -> Retailer:
    if name not in REGISTRY:
        raise KeyError(f"unknown retailer '{name}'. Known: {sorted(REGISTRY)}")
    return REGISTRY[name]
