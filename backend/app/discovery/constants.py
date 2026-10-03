"""Discovery V1 constants (YouTube search + DataForSEO)."""

from __future__ import annotations

SOURCE_EXTERNAL_YOUTUBE = "external_youtube"
SOURCE_DATAFORSEO = "dataforseo"
SOURCE_MIXED = "mixed"

SOURCE_KINDS = frozenset({SOURCE_EXTERNAL_YOUTUBE, SOURCE_DATAFORSEO, SOURCE_MIXED})

CONTENT_TIMELY = "timely"
CONTENT_EVERGREEN = "evergreen"
CONTENT_HYBRID = "hybrid"
CONTENT_TYPES = frozenset({CONTENT_TIMELY, CONTENT_EVERGREEN, CONTENT_HYBRID})

STATUS_ACTIVE = "active"
STATUS_REJECTED = "rejected"

# Seed / run caps — keep YouTube quota bounded (search.list = 100 units each).
MAX_SEED_QUERIES = 4
YOUTUBE_RESULTS_PER_QUERY = 5
NEWS_RESULTS_PER_QUERY = 8
MAX_CANDIDATES_PER_RUN = 40

RELEVANCE_ACCEPT_THRESHOLD = 45.0
DEDUP_TITLE_JACCARD = 0.55
DEDUP_EMBEDDING_COSINE = 0.85

DEFAULT_SEED_QUERIES = (
    "business economics explained",
    "company earnings business model",
    "corporate strategy money",
    "industry economics",
)

RELEVANT_TOKENS = frozenset(
    {
        "business",
        "company",
        "companies",
        "corporate",
        "economy",
        "economic",
        "economics",
        "finance",
        "financial",
        "market",
        "markets",
        "money",
        "revenue",
        "profit",
        "earnings",
        "investment",
        "investor",
        "bank",
        "banking",
        "credit",
        "debt",
        "inflation",
        "interest",
        "rate",
        "fed",
        "pricing",
        "price",
        "cost",
        "margin",
        "supply",
        "demand",
        "industry",
        "industries",
        "acquisition",
        "merger",
        "ipo",
        "stock",
        "shares",
        "layoff",
        "hiring",
        "wages",
        "salary",
        "consumer",
        "retail",
        "manufacturing",
        "technology",
        "ai",
        "semiconductor",
        "energy",
        "oil",
        "housing",
        "real",
        "estate",
        "insurance",
        "regulation",
        "antitrust",
        "monopoly",
        "oligopoly",
        "tariff",
        "trade",
        "startup",
        "venture",
        "private",
        "equity",
        "hedge",
        "fund",
        "ceo",
        "cfo",
        "shareholder",
        "capex",
        "infrastructure",
        "data",
        "center",
        "cloud",
        "subscription",
        "fee",
        "fees",
    }
)

IRRELEVANT_TOKENS = frozenset(
    {
        "celebrity",
        "gossip",
        "hollywood",
        "nba",
        "nfl",
        "mlb",
        "soccer",
        "football",
        "hollywood",
        "movie",
        "hollywood",
        "fashion",
        "dating",
        "horoscope",
        "recipe",
        "cooking",
        "gaming",
        "esports",
        "meme",
        "tiktok",
        "influencer",
        "wedding",
        "reality",
        "tv",
    }
)

DATAFORSEO_BASE = "https://api.dataforseo.com/v3"
DATAFORSEO_NEWS_PATH = "/serp/google/news/live/advanced"
DATAFORSEO_ORGANIC_PATH = "/serp/google/organic/live/advanced"
DATAFORSEO_TRENDS_PATH = "/keywords_data/google_trends/explore/live"
DATAFORSEO_SEARCH_VOLUME_PATH = "/keywords_data/google_ads/search_volume/live"

DISCOVERY_LOCATION_CODE = 2840  # United States
DISCOVERY_LANGUAGE_CODE = "en"
