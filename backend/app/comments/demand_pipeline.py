from __future__ import annotations

from sqlalchemy.orm import Session

from app.comments.demand import (
    ALL_FAMILIES,
    CLUSTER_VERSION,
    EMBED_VERSION,
    cluster_by_cosine,
    cluster_title,
    collapse_members_by_author,
    collapse_unique_authors,
    demand_score,
    embed_payloads,
    embedding_hash,
    is_scored_demand_text,
    minmax_scores,
    related_wordings,
)
from app.comments.voyage import VoyageClient, VoyageEmbedder, VoyageError
from app.config import get_settings
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import Comment, CommentClassification, IngestionJob, Video
from app.models.demand import CommentCluster, CommentClusterMember, CommentEmbedding

log = get_logger("comments.demand_pipeline")

ACTIVE_JOB = {"pending", "running", "retrying"}


def existing_open_job(db: Session, channel_id: str) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.job_type == "cluster_comments",
            IngestionJob.channel_id == channel_id,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .first()
    )


def enqueue_demand_job(db: Session, channel_id: str) -> IngestionJob | None:
    if existing_open_job(db, channel_id):
        return None
    from app.models import Channel
    ch = db.get(Channel, channel_id)
    if not ch:
        return None
    job = IngestionJob(
        id=new_id(),
        job_type="cluster_comments",
        status="pending",
        workspace_id=ch.workspace_id,
        channel_id=channel_id,
        input_ref=channel_id,
        provider="voyage",
        progress={"stage": "queued", "channel_id": channel_id, "version": EMBED_VERSION},
    )
    db.add(job)
    db.flush()
    db.commit()
    log.info("demand_job_enqueued", channel_id=channel_id, job_id=job.id)
    return job


def cluster_one(db: Session, job: IngestionJob, client: VoyageEmbedder | None = None) -> IngestionJob:
    settings = get_settings()
    job.attempts = (job.attempts or 0) + 1
    job.started_at = job.started_at or now_utc()
    db.commit()
    channel_id = job.channel_id
    if not channel_id:
        job.status = "failed"
        job.error = "Channel not found for demand job"
        job.finished_at = now_utc()
        db.commit()
        return job

    owns = client is None
    client = client or VoyageClient(settings=settings)
    model = settings.voyage_embedding_model
    try:
        stored, skipped = _upsert_embeddings(db, channel_id, job.id, client, model)
        counts = _rebuild_clusters(db, channel_id, job.id)
        job.status = "completed"
        job.error = None
        job.item_count = stored
        job.skipped_count = skipped
        job.finished_at = now_utc()
        job.progress = {
            **dict(job.progress or {}),
            "stage": "done",
            "embedded": stored,
            "skipped": skipped,
            "clusters": counts,
            "model": model,
        }
        log.info("demand_job_finished", job_id=job.id, stored=stored, clusters=counts)
    except VoyageError as exc:
        job.status = "failed"
        job.error = str(exc)
        job.finished_at = now_utc()
        log.info("demand_job_finished", job_id=job.id, status="failed")
    except Exception as exc:
        job.status = "failed"
        job.error = str(exc)
        job.finished_at = now_utc()
        log.exception("demand_job_failed", job_id=job.id)
    finally:
        if owns and hasattr(client, "close"):
            client.close()
        db.commit()
    return job


def _classified_rows(db: Session, channel_id: str) -> list[tuple[Comment, CommentClassification, str]]:
    rows = (
        db.query(Comment, CommentClassification, Video.id)
        .join(CommentClassification, CommentClassification.comment_id == Comment.id)
        .join(Video, Video.id == Comment.video_id)
        .filter(Video.channel_id == channel_id)
        .all()
    )
    return [(c, cl, channel_id) for c, cl, _vid in rows]


def _upsert_embeddings(
    db: Session,
    channel_id: str,
    job_id: str,
    client: VoyageEmbedder,
    model: str,
) -> tuple[int, int]:
    existing = {
        (row.comment_id, row.family): row
        for row in db.query(CommentEmbedding).filter(CommentEmbedding.channel_id == channel_id).all()
    }
    pending: list[tuple[Comment, str, str, CommentEmbedding | None]] = []
    skipped = 0
    for comment, classification, _ in _classified_rows(db, channel_id):
        for family, text in embed_payloads(classification, comment):
            digest = embedding_hash(family, text, model)
            row = existing.get((comment.id, family))
            if row and row.content_hash == digest and row.model == model:
                skipped += 1
                continue
            pending.append((comment, family, text, row))
    stored = 0
    if pending:
        vectors, _tokens = client.embed([text for _c, _f, text, _r in pending], model=model)
        if len(vectors) != len(pending):
            raise VoyageError("Voyage returned the wrong number of embeddings")
        for (comment, family, text, row), vec in zip(pending, vectors, strict=True):
            digest = embedding_hash(family, text, model)
            if row is None:
                row = CommentEmbedding(
                    id=new_id(),
                    comment_id=comment.id,
                    video_id=comment.video_id,
                    channel_id=channel_id,
                )
                db.add(row)
                existing[(comment.id, family)] = row
            row.family = family
            row.text = text
            row.content_hash = digest
            row.model = model
            row.embedding = vec
            row.ingestion_job_id = job_id
            stored += 1
        db.flush()
    return stored, skipped


def _rebuild_clusters(db: Session, channel_id: str, job_id: str) -> int:
    old_ids = [row.id for row in db.query(CommentCluster).filter(CommentCluster.channel_id == channel_id).all()]
    if old_ids:
        db.query(CommentClusterMember).filter(CommentClusterMember.cluster_id.in_(old_ids)).delete(
            synchronize_session=False
        )
        db.query(CommentCluster).filter(CommentCluster.id.in_(old_ids)).delete(synchronize_session=False)
        db.flush()

    embeddings = db.query(CommentEmbedding).filter(CommentEmbedding.channel_id == channel_id).all()
    comment_ids = {e.comment_id for e in embeddings}
    comments = (
        {c.id: c for c in db.query(Comment).filter(Comment.id.in_(comment_ids)).all()} if comment_ids else {}
    )
    built = 0
    now = now_utc()
    for family in ALL_FAMILIES:
        family_rows = [e for e in embeddings if e.family == family]
        if family in ("request", "question"):
            family_rows = [e for e in family_rows if is_scored_demand_text(e.text)]
        if not family_rows:
            continue
        groups = cluster_by_cosine(
            [e.id for e in family_rows],
            [e.embedding for e in family_rows],
        )
        by_id = {e.id: e for e in family_rows}
        raw_scores: list[float] = []
        drafts: list[dict] = []
        for member_ids in groups:
            members_meta = []
            for eid in member_ids:
                emb = by_id[eid]
                comment = comments.get(emb.comment_id)
                like = int(getattr(comment, "like_count", 0) or 0) if comment else 0
                members_meta.append(
                    {
                        "text": emb.text,
                        "likes": like,
                        "emb": emb,
                        "comment": comment,
                        "author": getattr(comment, "author_channel_id", None)
                        or getattr(comment, "author_display_name", None),
                        "video_id": emb.video_id,
                    }
                )
            members_meta = collapse_members_by_author(members_meta)
            stats = collapse_unique_authors(members_meta)
            drafts.append(
                {
                    "members": members_meta,
                    "videos": stats["videos"],
                    "likes": stats["likes"],
                    "authors": stats["authors"],
                    "raw": demand_score(
                        comments=stats["authors"], videos=stats["videos"], likes=stats["likes"]
                    ),
                }
            )
            raw_scores.append(drafts[-1]["raw"])
        scaled = minmax_scores(raw_scores)
        for draft, score in zip(drafts, scaled, strict=True):
            cluster = CommentCluster(
                id=new_id(),
                channel_id=channel_id,
                family=family,
                title=cluster_title(draft["members"]),
                comment_count=draft["authors"],
                video_count=draft["videos"],
                like_sum=draft["likes"],
                score=score,
                version=CLUSTER_VERSION,
                built_at=now,
                ingestion_job_id=job_id,
            )
            db.add(cluster)
            db.flush()
            for meta in draft["members"]:
                db.add(
                    CommentClusterMember(
                        id=new_id(),
                        cluster_id=cluster.id,
                        comment_id=meta["emb"].comment_id,
                        embedding_id=meta["emb"].id,
                        text=meta["text"],
                    )
                )
            built += 1
    db.flush()
    return built
