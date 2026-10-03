from __future__ import annotations

SCORING_VERSION = "opportunity_score_v1b"

# Positive weights sum to 1.0; subtractive terms applied after.
WEIGHT_PROFILES: dict[str, dict[str, float]] = {
    "balanced": {
        "demand": 0.20,
        "performance": 0.14,
        "audience_gap": 0.14,
        "momentum": 0.07,
        "emerging": 0.04,
        "novelty": 0.10,
        "framework_fit": 0.10,
        "packaging_fit": 0.08,
        "timeliness": 0.04,
        "evergreen": 0.03,
        "supply": 0.08,
        "saturation": 0.07,
    },
    "whitespace": {
        "demand": 0.22,
        "performance": 0.10,
        "audience_gap": 0.22,
        "momentum": 0.05,
        "emerging": 0.04,
        "novelty": 0.16,
        "framework_fit": 0.06,
        "packaging_fit": 0.06,
        "timeliness": 0.03,
        "evergreen": 0.02,
        "supply": 0.12,
        "saturation": 0.06,
    },
    "growth": {
        "demand": 0.12,
        "performance": 0.22,
        "audience_gap": 0.08,
        "momentum": 0.14,
        "emerging": 0.08,
        "novelty": 0.06,
        "framework_fit": 0.12,
        "packaging_fit": 0.08,
        "timeliness": 0.10,
        "evergreen": 0.02,
        "supply": 0.04,
        "saturation": 0.04,
    },
}

DEFAULT_WEIGHT_PROFILE = "balanced"

BAND_TO_SCORE = {
    "High": 85.0,
    "Med": 55.0,
    "Low": 25.0,
    "Unknown": None,
    "Rising": 80.0,
    "Flat": 40.0,
}

MAX_THEME_CANDIDATES = 40
MAX_PATTERN_CANDIDATES = 20

POSITIVE_COMPONENT_KEYS = (
    "demand",
    "performance",
    "audience_gap",
    "momentum",
    "emerging",
    "novelty",
    "framework_fit",
    "packaging_fit",
    "timeliness",
    "evergreen",
)
NEGATIVE_COMPONENT_KEYS = ("supply", "saturation")
