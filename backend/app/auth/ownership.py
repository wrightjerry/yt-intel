from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Channel, IngestionJob, Video


def require_channel(db: Session, workspace_id: str, channel_id: str) -> Channel:
    channel = (
        db.query(Channel)
        .filter(Channel.id == channel_id, Channel.workspace_id == workspace_id)
        .one_or_none()
    )
    if not channel:
        raise HTTPException(404, "Channel not found")
    return channel


def require_video(db: Session, workspace_id: str, video_id: str) -> Video:
    video = (
        db.query(Video)
        .join(Channel, Channel.id == Video.channel_id)
        .filter(Video.id == video_id, Channel.workspace_id == workspace_id)
        .one_or_none()
    )
    if not video:
        raise HTTPException(404, "Video not found")
    return video


def require_job(db: Session, workspace_id: str, job_id: str) -> IngestionJob:
    job = (
        db.query(IngestionJob)
        .filter(IngestionJob.id == job_id, IngestionJob.workspace_id == workspace_id)
        .one_or_none()
    )
    if not job:
        raise HTTPException(404, "Job not found")
    return job


def workspace_id_for_channel(db: Session, channel_id: str) -> str:
    wid = db.query(Channel.workspace_id).filter(Channel.id == channel_id).scalar()
    if not wid:
        raise HTTPException(404, "Channel not found")
    return wid
