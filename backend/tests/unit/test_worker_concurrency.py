from app.config import Settings
from app.jobs import worker


def test_worker_concurrency_default():
    s = Settings()
    assert s.worker_concurrency == 4
    assert s.workspace_max_running_jobs == 4


def test_start_worker_spawns_configured_threads(monkeypatch):
    worker.stop_worker()
    monkeypatch.setattr(
        worker,
        "get_settings",
        lambda: Settings(worker_concurrency=3, worker_poll_seconds=0.05),
    )

    class FakeSession:
        def close(self):
            return None

    monkeypatch.setattr(worker, "get_session_factory", lambda: (lambda: FakeSession()))
    monkeypatch.setattr(worker, "process_one", lambda db: False)

    worker.start_worker()
    try:
        alive = [t for t in worker._threads if t.is_alive()]
        assert len(alive) == 3
        assert {t.name for t in alive} == {
            "yt-intel-worker-0",
            "yt-intel-worker-1",
            "yt-intel-worker-2",
        }
        # Second start is a no-op while threads live
        worker.start_worker()
        assert len([t for t in worker._threads if t.is_alive()]) == 3
    finally:
        worker.stop_worker()


def test_claim_next_job_passes_workspace_cap(monkeypatch):
    captured: dict = {}

    class FakeResult:
        def first(self):
            return None

    class FakeDB:
        def execute(self, stmt, params=None):
            captured["sql"] = str(stmt)
            captured["params"] = params
            return FakeResult()

        def get(self, *a, **k):
            return None

        def commit(self):
            return None

    monkeypatch.setattr(
        worker,
        "get_settings",
        lambda: Settings(workspace_max_running_jobs=2),
    )
    assert worker.claim_next_job(FakeDB()) is None
    assert captured["params"] == {"max_per_ws": 2}
    assert "max_per_ws" in captured["sql"] or ":max_per_ws" in captured["sql"]
