"""Integration: Market pattern boards are workspace-scoped."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.config import get_settings
from app.db.session import get_db
from app.ingestion.persist import new_id, upsert_video
from app.main import app
from app.market.constants import TAXONOMY_VERSION
from app.models import (
    Channel,
    ChannelMarketCohort,
    ContentAnalysisRun,
    ContentStructureSummary,
    Video,
    VideoPerformanceMetric,
    Workspace,
)


@pytest.fixture()
def db():
    from app.db.session import get_session_factory

    Session = get_session_factory()
    session = Session()
    try:
        yield session
        session.rollback()
    finally:
        session.close()


def _ws(db, name: str) -> Workspace:
    w = Workspace(id=str(uuid4()), name=name)
    db.add(w)
    db.flush()
    return w


def _seed(db, workspace_id: str, yt_ch: str, yt_vid: str, title: str, archetype: str):
    settings = get_settings()
    collected = datetime.now(timezone.utc)
    ch = Channel(
        id=new_id(),
        workspace_id=workspace_id,
        youtube_channel_id=yt_ch,
        title=title,
        subscriber_count=100,
        hidden_subscriber_count=False,
        video_count=1,
        view_count=1000,
    )
    db.add(ch)
    db.flush()
    video = upsert_video(
        db,
        ch,
        {
            "youtube_video_id": yt_vid,
            "title": f"{title} video",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 5000,
            "like_count": 10,
            "comment_count": 0,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    db.add(
        VideoPerformanceMetric(
            id=new_id(),
            video_id=video.id,
            reference_group="all_longform",
            relative_performance=2.5,
            performance_bucket="breakout",
            calculation_version=settings.calculation_version,
            calculated_at=collected,
        )
    )
    run = ContentAnalysisRun(
        id=new_id(),
        video_id=video.id,
        channel_id=ch.id,
        status="completed",
        analysis_version="content_v1",
        prompt_version="framework_extractor_v1",
        model=settings.anthropic_framework_model or settings.anthropic_model or "test-model",
        source_hash="testhash",
        chunk_count=1,
    )
    db.add(run)
    db.flush()
    db.add(
        ContentStructureSummary(
            id=new_id(),
            run_id=run.id,
            video_id=video.id,
            channel_id=ch.id,
            archetype=archetype,
            archetype_rationale="test",
            prompt_version="framework_extractor_v1",
            model=run.model,
        )
    )
    db.flush()
    return ch, video


def _scrub(db, *workspaces: Workspace):
    for w in workspaces:
        chs = db.query(Channel).filter(Channel.workspace_id == w.id).all()
        for ch in chs:
            vids = db.query(Video).filter(Video.channel_id == ch.id).all()
            ids = [v.id for v in vids]
            if ids:
                db.query(ContentStructureSummary).filter(
                    ContentStructureSummary.video_id.in_(ids)
                ).delete(synchronize_session=False)
                db.query(ContentAnalysisRun).filter(ContentAnalysisRun.video_id.in_(ids)).delete(
                    synchronize_session=False
                )
                db.query(VideoPerformanceMetric).filter(
                    VideoPerformanceMetric.video_id.in_(ids)
                ).delete(synchronize_session=False)
                db.query(Video).filter(Video.id.in_(ids)).delete(synchronize_session=False)
            db.query(ChannelMarketCohort).filter(ChannelMarketCohort.channel_id == ch.id).delete(
                synchronize_session=False
            )
            db.delete(ch)
        db.delete(w)
    db.commit()


@pytest.mark.integration
def test_market_patterns_scoped(db):
    from app.content.pipeline import framework_model

    a = _ws(db, "Pat A")
    b = _ws(db, "Pat B")
    # Force model match: framework_model reads settings
    model = framework_model(get_settings())
    # Patch seed to use same model string — re-seed carefully
    settings = get_settings()
    collected = datetime.now(timezone.utc)

    def seed(ws_id, yt_ch, yt_vid, title, archetype):
        ch = Channel(
            id=new_id(),
            workspace_id=ws_id,
            youtube_channel_id=yt_ch,
            title=title,
            subscriber_count=100,
            hidden_subscriber_count=False,
            video_count=1,
            view_count=1000,
        )
        db.add(ch)
        db.flush()
        video = upsert_video(
            db,
            ch,
            {
                "youtube_video_id": yt_vid,
                "title": f"{title} Every Level",
                "published_at": collected,
                "duration_seconds": 600,
                "view_count": 5000,
                "like_count": 10,
                "comment_count": 0,
                "privacy_status": "public",
            },
            collected_at=collected,
            settings=settings,
        )
        db.add(
            VideoPerformanceMetric(
                id=new_id(),
                video_id=video.id,
                reference_group="all_longform",
                relative_performance=2.5,
                performance_bucket="breakout",
                calculation_version=settings.calculation_version,
                calculated_at=collected,
            )
        )
        run = ContentAnalysisRun(
            id=new_id(),
            video_id=video.id,
            channel_id=ch.id,
            status="completed",
            analysis_version="content_v1",
            prompt_version="framework_extractor_v1",
            model=model,
            source_hash="testhash",
            chunk_count=1,
        )
        db.add(run)
        db.flush()
        db.add(
            ContentStructureSummary(
                id=new_id(),
                run_id=run.id,
                video_id=video.id,
                channel_id=ch.id,
                archetype=archetype,
                archetype_rationale="test",
                prompt_version="framework_extractor_v1",
                model=model,
            )
        )
        db.flush()
        return ch, video

    ca, va = seed(a.id, "UCpatA0000000001", "vidPatA000001", "Alpha", "playbook")
    seed(b.id, "UCpatB0000000001", "vidPatB000001", "Beta", "ladder")
    db.flush()

    def override_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_db
    try:
        app.dependency_overrides[get_workspace_context] = lambda: WorkspaceContext(
            user_id="u-a", workspace_id=a.id
        )
        with TestClient(app) as client:
            r = client.get("/api/market/patterns?board=frameworks")
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["taxonomy_version"] == TAXONOMY_VERSION
            assert body["population_n"] == 1
            labels = {p["label"] for p in body["patterns"]}
            assert "playbook" in labels
            assert "ladder" not in labels

            r = client.get(
                "/api/market/patterns/evidence",
                params={"board": "frameworks", "label": "playbook"},
            )
            assert r.status_code == 200
            ev = r.json()
            assert ev["total"] == 1
            assert ev["items"][0]["video_id"] == va.id
            assert ev["items"][0]["channel_id"] == ca.id

            r = client.get("/api/market/patterns?board=nope")
            assert r.status_code == 400
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _scrub(db, a, b)
