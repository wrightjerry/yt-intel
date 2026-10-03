"""Channel market cohort get/set (Phase 6A)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.ingestion.persist import new_id, now_utc
from app.market.constants import COHORT_VALUES
from app.models import Channel, ChannelMarketCohort


def list_workspace_channel_ids(db: Session, workspace_id: str) -> list[str]:
    rows = (
        db.query(Channel.id)
        .filter(Channel.workspace_id == workspace_id, Channel.archived_at.is_(None))
        .order_by(Channel.title.asc())
        .all()
    )
    return [r[0] for r in rows]


def get_cohort_map(db: Session, workspace_id: str) -> dict[str, str | None]:
    ids = list_workspace_channel_ids(db, workspace_id)
    if not ids:
        return {}
    assigned = {
        row.channel_id: row.cohort
        for row in db.query(ChannelMarketCohort)
        .filter(
            ChannelMarketCohort.workspace_id == workspace_id,
            ChannelMarketCohort.channel_id.in_(ids),
        )
        .all()
    }
    return {cid: assigned.get(cid) for cid in ids}


def list_channel_cohorts(db: Session, workspace_id: str) -> list[dict]:
    channels = (
        db.query(Channel)
        .filter(Channel.workspace_id == workspace_id, Channel.archived_at.is_(None))
        .order_by(Channel.title.asc())
        .all()
    )
    if not channels:
        return []
    assigned = {
        row.channel_id: row.cohort
        for row in db.query(ChannelMarketCohort)
        .filter(
            ChannelMarketCohort.workspace_id == workspace_id,
            ChannelMarketCohort.channel_id.in_([c.id for c in channels]),
        )
        .all()
    }
    return [
        {
            "channel_id": c.id,
            "title": c.title,
            "cohort": assigned.get(c.id),
        }
        for c in channels
    ]


def upsert_cohort(
    db: Session,
    workspace_id: str,
    channel_id: str,
    cohort: str | None,
) -> None:
    """Set cohort; None clears the assignment (unassigned)."""
    existing = (
        db.query(ChannelMarketCohort)
        .filter_by(workspace_id=workspace_id, channel_id=channel_id)
        .one_or_none()
    )
    if cohort is None:
        if existing:
            db.delete(existing)
        return
    if cohort not in COHORT_VALUES:
        raise ValueError(f"invalid cohort: {cohort}")
    if existing:
        existing.cohort = cohort
        existing.updated_at = now_utc()
        return
    db.add(
        ChannelMarketCohort(
            id=new_id(),
            workspace_id=workspace_id,
            channel_id=channel_id,
            cohort=cohort,
            updated_at=now_utc(),
        )
    )
