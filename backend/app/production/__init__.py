"""Phase 8A production package."""

from app.production.manual import create_project_from_topic
from app.production.pipeline import (
    approve_for_script,
    create_project,
    disable_claim,
    enqueue_research,
    run_research_job,
)
from app.production.script import (
    approve_script_revision,
    enqueue_script_editorial_revise,
    enqueue_script_generation,
    get_latest_revision,
    list_revisions,
    patch_script_revision,
    run_generate_script_job,
)

__all__ = [
    "approve_for_script",
    "approve_script_revision",
    "create_project",
    "create_project_from_topic",
    "disable_claim",
    "enqueue_research",
    "enqueue_script_editorial_revise",
    "enqueue_script_generation",
    "get_latest_revision",
    "list_revisions",
    "patch_script_revision",
    "run_generate_script_job",
    "run_research_job",
]
