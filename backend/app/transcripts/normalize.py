from __future__ import annotations

import re

from app.transcripts.types import NormalizedTranscript, TimedSegment

_SRT_TS = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)


def _as_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _maybe_ms(value: float, *, treat_as_ms: bool) -> float:
    if treat_as_ms:
        return value / 1000.0
    return value


def _looks_like_ms(value: float | None) -> bool:
    if value is None:
        return False
    return value >= 1000


def _clock_to_seconds(h: str, m: str, s: str, frac: str) -> float:
    ms = frac.ljust(3, "0")[:3]
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def _parse_srt(block: str) -> list[TimedSegment]:
    segments: list[TimedSegment] = []
    parts = re.split(r"\n\s*\n", block.strip())
    for part in parts:
        match = _SRT_TS.search(part)
        if not match:
            continue
        start = _clock_to_seconds(*match.groups()[:4])
        end = _clock_to_seconds(*match.groups()[4:])
        text_lines = []
        after = part[match.end() :].strip()
        for line in after.splitlines():
            stripped = line.strip()
            if stripped and not stripped.isdigit():
                text_lines.append(stripped)
        text = " ".join(text_lines).strip()
        if not text:
            continue
        segments.append(
            TimedSegment(
                start_seconds=start,
                end_seconds=end,
                duration_seconds=max(end - start, 0.0),
                text=text,
            )
        )
    return segments


def _language(item: dict, nested: dict | None) -> str | None:
    for source in (item, nested or {}):
        for key in ("language_code", "languageCode", "language", "lang"):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                code = value.strip()
                if len(code) <= 8 and code.isascii() and code.replace("-", "").isalpha():
                    return code.lower()
                # "English" etc. — keep only if no code later
    for source in (item, nested or {}):
        value = source.get("language")
        if isinstance(value, str) and value.strip():
            lowered = value.strip().lower()
            mapping = {"english": "en", "spanish": "es", "french": "fr", "german": "de"}
            return mapping.get(lowered, lowered)
    return None


def _video_id(item: dict) -> str | None:
    for key in ("video_id", "videoId"):
        value = item.get(key)
        if isinstance(value, str) and value.strip() and " " not in value.strip():
            return value.strip()
    value = item.get("id")
    if isinstance(value, str) and 8 <= len(value) <= 16 and " " not in value:
        return value
    url = item.get("url") or item.get("youtube_url")
    if isinstance(url, str) and "v=" in url:
        return url.split("v=", 1)[1].split("&")[0] or None
    return None


def _bool_or_none(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _transcript_type(is_generated: bool | None, source_type: object) -> str | None:
    if isinstance(source_type, str) and source_type.strip():
        lowered = source_type.strip().lower().replace(" ", "-")
        if lowered in {"manual"}:
            return "manual"
        if lowered in {"generated", "auto", "auto-generated"}:
            return "generated"
    if is_generated is True:
        return "generated"
    if is_generated is False:
        return "manual"
    return None


def _segment_from_dict(raw: dict) -> TimedSegment | None:
    text = raw.get("text") or raw.get("snippet") or ""
    if not isinstance(text, str) or not text.strip():
        return None

    start = None
    duration = None
    end = None

    if "offset" in raw:
        offset = _as_float(raw.get("offset"))
        duration = _as_float(raw.get("duration") or raw.get("dur"))
        start = _maybe_ms(offset, treat_as_ms=_looks_like_ms(offset)) if offset is not None else None
        if duration is not None and _looks_like_ms(duration):
            duration = duration / 1000.0
    else:
        start = _as_float(raw.get("start") if raw.get("start") is not None else raw.get("start_seconds"))
        if start is None:
            start_ms = _as_float(raw.get("startMs") or raw.get("start_ms"))
            if start_ms is not None:
                start = start_ms / 1000.0
        duration = _as_float(raw.get("duration") if raw.get("duration") is not None else raw.get("duration_seconds"))
        if duration is None:
            dur_ms = _as_float(raw.get("durationMs") or raw.get("dur"))
            if dur_ms is not None:
                duration = dur_ms / 1000.0 if _looks_like_ms(dur_ms) else dur_ms
        end = _as_float(raw.get("end") if raw.get("end") is not None else raw.get("end_seconds"))
        if end is None:
            ts = raw.get("timestamp")
            if isinstance(ts, (list, tuple)) and len(ts) >= 2:
                start = _as_float(ts[0]) if start is None else start
                end = _as_float(ts[1])

    if start is None:
        return None
    if end is None:
        if duration is None:
            duration = 0.0
        end = start + duration
    if duration is None:
        duration = max(end - start, 0.0)
    return TimedSegment(
        start_seconds=start,
        end_seconds=end,
        duration_seconds=duration,
        text=text.strip(),
    )


def _extract_raw_segments(item: dict) -> list[dict] | str | None:
    for key in ("timestamped", "segments", "snippets", "captions"):
        value = item.get(key)
        if isinstance(value, list) and value:
            return value
        if isinstance(value, str) and value.strip():
            return value
    transcript = item.get("transcript")
    if isinstance(transcript, list):
        return transcript
    if isinstance(transcript, dict):
        for key in ("segments", "chunks", "snippets"):
            value = transcript.get(key)
            if isinstance(value, list):
                return value
        if isinstance(transcript.get("text"), str) and not transcript.get("segments"):
            return None
    for key in ("srt", "vtt"):
        if isinstance(item.get(key), str) and item[key].strip():
            return item[key]
    return None


def _nested_transcript(item: dict) -> dict | None:
    t = item.get("transcript")
    return t if isinstance(t, dict) else None


def normalize_transcript(item: dict) -> NormalizedTranscript:
    nested = _nested_transcript(item)
    raw = _extract_raw_segments(item)
    segments: list[TimedSegment] = []
    if isinstance(raw, str):
        segments = _parse_srt(raw)
    elif isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                seg = _segment_from_dict(entry)
                if seg:
                    segments.append(seg)

    is_generated = _bool_or_none(item.get("is_generated"))
    if is_generated is None:
        is_generated = _bool_or_none(item.get("is_auto_generated"))
    success = item.get("success")
    if success is None:
        success = bool(segments)
    error = item.get("error_message") or item.get("error")
    if isinstance(error, dict):
        error = error.get("message")
    if not isinstance(error, str):
        error = None if success else (str(error) if error else None)

    full_text = item.get("non_timestamped") or item.get("transcript_text") or item.get("full_text")
    if not isinstance(full_text, str):
        if nested and isinstance(nested.get("text"), str):
            full_text = nested["text"]
        else:
            full_text = None

    return NormalizedTranscript(
        video_id=_video_id(item),
        language=_language(item, nested),
        is_auto_generated=is_generated,
        transcript_type=_transcript_type(is_generated, item.get("source_type") or item.get("transcript_type")),
        segments=segments,
        full_text=full_text if isinstance(full_text, str) else None,
        keywords=extract_keywords(item),
        categories=extract_categories(item),
        success=bool(success),
        error_message=error,
    )


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list) or not value:
        return None
    out = [str(x).strip() for x in value if str(x).strip()]
    return out or None


def extract_keywords(item: dict) -> list[str] | None:
    """Copy provider tags/keywords. Never invent from speech."""
    return _string_list(item.get("tags") if item.get("tags") is not None else item.get("keywords"))


def extract_categories(item: dict) -> list[str] | None:
    return _string_list(item.get("categories"))
