from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.auth.caps import assert_can_add_channel, assert_can_enqueue_job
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
