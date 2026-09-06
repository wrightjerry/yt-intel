from __future__ import annotations

GOOD_QUALITY = {"excellent", "good", "usable"}


def should_fetch_transcript(
    *,
    existing_quality: str | None,
    existing_status: str | None,
    force: bool = False,
    stored_parser_version: str | None = None,
    current_parser_version: str | None = None,
) -> bool:
    if force:
        return True
    if existing_status is None and existing_quality is None:
        return True
    if existing_status in {"failed", "unavailable", "retrying"}:
        return True
    if existing_quality in {"poor", "failed", "unavailable"}:
        return True
    if existing_quality in GOOD_QUALITY:
        return False
    return True


def should_reprocess_from_raw(*, stored_parser_version: str | None, current_parser_version: str) -> bool:
    if not stored_parser_version:
        return True
    return stored_parser_version != current_parser_version
