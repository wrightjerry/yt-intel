from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.auth.caps import (
    assert_can_add_channel,
    assert_can_enqueue_job,
    assert_can_spend_youtube_quota,
    youtube_quota_snapshot,
)
from app.config import Settings
from app.models import Channel, IngestionJob, Workspace


def test_assert_can_add_channel_over_cap(monkeypatch):
    class FakeQ:
        def filter(self, *a, **k):
            return self

        def scalar(self):
            return 10

    class FakeDB:
        def query(self, *a, **k):
            return FakeQ()

    settings = Settings(workspace_max_channels=10)
    with pytest.raises(HTTPException) as exc:
        assert_can_add_channel(FakeDB(), "ws", settings=settings)
    assert exc.value.status_code == 429


def test_assert_can_enqueue_under_cap():
    class FakeQ:
        def filter(self, *a, **k):
            return self

        def scalar(self):
            return 3

    class FakeDB:
        def query(self, *a, **k):
            return FakeQ()

    settings = Settings(workspace_max_jobs_per_day=50)
    assert_can_enqueue_job(FakeDB(), "ws", settings=settings)


def test_assert_can_spend_youtube_blocks_workspace(monkeypatch):
    monkeypatch.setattr(
        "app.auth.caps.youtube_units_used",
        lambda db, *, since=None, workspace_id=None: 2000 if workspace_id else 2000,
    )
    settings = Settings(
        workspace_youtube_daily_quota=2000,
        youtube_daily_quota=10000,
        youtube_project_reserve=500,
    )
    with pytest.raises(HTTPException) as exc:
        assert_can_spend_youtube_quota(object(), "ws", settings=settings)
    assert exc.value.status_code == 429
    assert "Workspace YouTube quota" in exc.value.detail


def test_assert_can_spend_youtube_blocks_project_reserve(monkeypatch):
    monkeypatch.setattr(
        "app.auth.caps.youtube_units_used",
        lambda db, *, since=None, workspace_id=None: 100 if workspace_id else 9600,
    )
    settings = Settings(
        workspace_youtube_daily_quota=2000,
        youtube_daily_quota=10000,
        youtube_project_reserve=500,
    )
    with pytest.raises(HTTPException) as exc:
        assert_can_spend_youtube_quota(object(), "ws", settings=settings)
    assert exc.value.status_code == 429
    assert "project quota" in exc.value.detail.lower()


def test_youtube_quota_snapshot_ok(monkeypatch):
    monkeypatch.setattr(
        "app.auth.caps.youtube_units_used",
        lambda db, *, since=None, workspace_id=None: 100 if workspace_id else 500,
    )
    settings = Settings(
        workspace_youtube_daily_quota=2000,
        youtube_daily_quota=10000,
        youtube_project_reserve=500,
    )
    snap = youtube_quota_snapshot(object(), "ws", settings=settings)
    assert snap["used_units"] == 100
    assert snap["daily_budget"] == 2000
    assert snap["remaining_estimate"] == 1900
    assert snap["project_used_units"] == 500
    assert snap["block_reason"] is None
