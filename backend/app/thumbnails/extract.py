from __future__ import annotations

import json
import re
from typing import Any

ANALYZE_JOB_TYPE = "analyze_thumbnail"
ANALYSIS_VERSION = "thumbnail_v1"
PROMPT_VERSION = "thumbnail_extractor_v1"

SUBJECTS = frozenset(
    {
        "person",
        "company_logo",
        "product",
        "money",
        "chart",
        "document",
        "building",
        "technology",
        "symbol",
        "screen",
        "multiple_objects",
        "abstract",
        "other",
    }
)
LAYOUTS = frozenset(
    {
        "single_subject",
        "subject_plus_text",
        "subject_plus_logo",
        "person_plus_brand",
        "split_screen",
        "before_after",
        "chart_focused",
        "collage",
        "minimalist",
        "other",
    }
)
VISUAL_CONFLICTS = frozenset(
    {"none", "comparison", "competition", "decline", "transformation", "other"}
)
EMOTIONS = frozenset(
    {
        "curiosity",
        "shock",
        "fear",
        "mystery",
        "conflict",
        "failure",
        "success",
        "warning",
        "power",
        "other",
    }
)
ARCHETYPES = frozenset(
    {
        "face_plus_brand",
        "logo_plus_crisis",
        "big_number_object",
        "before_after",
        "vs_split",
        "ceo_plus_money",
        "mystery_object",
        "document_evidence",
        "chart_financial",
        "single_familiar_object",
        "minimal_curiosity",
        "other",
    }
)
TITLE_THUMB_RELATIONSHIPS = frozenset(
    {
        "duplicate",
        "complementary",
        "contrast",
        "amplification",
        "different_info",
        "potential_mismatch",
        "other",
    }
)

_JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def text_density_from_words(word_count: int) -> str:
    n = max(0, int(word_count or 0))
    if n == 0:
        return "none"
    if n <= 2:
        return "minimal"
    if n <= 5:
        return "moderate"
    return "heavy"


def media_type_for_format(file_format: str) -> str:
    f = (file_format or "").lower().strip()
    if f in {"jpg", "jpeg"}:
        return "image/jpeg"
    if f == "png":
        return "image/png"
    if f == "webp":
        return "image/webp"
    if f == "gif":
        return "image/gif"
    return "image/jpeg"


def build_extract_prompt(*, title: str) -> tuple[str, str]:
    system = (
        "You analyze YouTube video thumbnails for packaging research. "
        "Reply with a single JSON object only (no markdown). "
        "Use only the closed menus provided. Do not invent CTR or performance claims."
    )
    payload = {
        "video_title": title,
        "subjects": sorted(SUBJECTS),
        "layouts": sorted(LAYOUTS),
        "visual_conflicts": sorted(VISUAL_CONFLICTS),
        "emotions": sorted(EMOTIONS),
        "archetypes": sorted(ARCHETYPES),
        "title_thumb_relationships": sorted(TITLE_THUMB_RELATIONSHIPS),
        "schema": {
            "visible_text": "string OCR-ish readable text on thumb",
            "text_word_count": "int",
            "text_char_count": "int",
            "numbers_present": "bool",
            "currency_present": "bool",
            "percent_present": "bool",
            "face_present": "bool",
            "face_count": "int",
            "logo_present": "bool",
            "brand_count": "int",
            "primary_brands": "0-5 short brand strings",
            "primary_subject": "one of subjects",
            "secondary_subjects": "0-2 of subjects",
            "layout": "one of layouts",
            "split_screen": "bool",
            "visual_conflict": "one of visual_conflicts",
            "primary_emotion": "one of emotions",
            "secondary_emotions": "0-2 of emotions",
            "primary_archetype": "one of archetypes",
            "secondary_archetype": "nullable archetype",
            "title_thumb_relationship": "one of title_thumb_relationships",
            "confidence": "0-1 float",
            "evidence_notes": "short string",
        },
    }
    user = (
        "Inspect the attached thumbnail image with this video title and menus. "
        "Return JSON matching schema.\n" + json.dumps(payload, ensure_ascii=False)
    )
    return system, user


def parse_extract_response(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    m = _JSON_FENCE.search(raw)
    if m:
        raw = m.group(1).strip()
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("extract response must be a JSON object")
    return data


def _menu(val: Any, allowed: frozenset[str], default: str = "other") -> str:
    s = str(val or "").strip()
    return s if s in allowed else default


def _menu_list(val: Any, allowed: frozenset[str], *, cap: int) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for x in val:
        s = str(x or "").strip()
        if s in allowed and s not in out:
            out.append(s)
        if len(out) >= cap:
            break
    return out


def _brands(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for x in val:
        s = str(x or "").strip()[:40]
        if s and s not in out:
            out.append(s)
        if len(out) >= 5:
            break
    return out


def normalize_extract(raw: dict[str, Any]) -> dict[str, Any]:
    words = int(raw.get("text_word_count") or 0)
    chars = int(raw.get("text_char_count") or 0)
    face_count = max(0, int(raw.get("face_count") or 0))
    brand_count = max(0, int(raw.get("brand_count") or 0))
    conf = float(raw.get("confidence") or 0)
    conf = max(0.0, min(1.0, conf))
    sec_arch = raw.get("secondary_archetype")
    secondary_archetype = None
    if sec_arch is not None and str(sec_arch).strip():
        secondary_archetype = _menu(sec_arch, ARCHETYPES)
    return {
        "visible_text": str(raw.get("visible_text") or "")[:2000],
        "text_word_count": max(0, words),
        "text_char_count": max(0, chars),
        "text_density": text_density_from_words(words),
        "numbers_present": bool(raw.get("numbers_present")),
        "currency_present": bool(raw.get("currency_present")),
        "percent_present": bool(raw.get("percent_present")),
        "face_present": bool(raw.get("face_present")),
        "face_count": face_count,
        "logo_present": bool(raw.get("logo_present")),
        "brand_count": brand_count,
        "primary_brands": _brands(raw.get("primary_brands")),
        "primary_subject": _menu(raw.get("primary_subject"), SUBJECTS),
        "secondary_subjects": _menu_list(raw.get("secondary_subjects"), SUBJECTS, cap=2),
        "layout": _menu(raw.get("layout"), LAYOUTS),
        "split_screen": bool(raw.get("split_screen")),
        "visual_conflict": _menu(raw.get("visual_conflict"), VISUAL_CONFLICTS, default="none"),
        "primary_emotion": _menu(raw.get("primary_emotion"), EMOTIONS),
        "secondary_emotions": _menu_list(raw.get("secondary_emotions"), EMOTIONS, cap=2),
        "primary_archetype": _menu(raw.get("primary_archetype"), ARCHETYPES),
        "secondary_archetype": secondary_archetype,
        "title_thumb_relationship": _menu(
            raw.get("title_thumb_relationship"), TITLE_THUMB_RELATIONSHIPS
        ),
        "confidence": conf,
        "evidence_notes": str(raw.get("evidence_notes") or "")[:1000],
    }
