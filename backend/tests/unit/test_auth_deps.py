from uuid import uuid4

from app.auth.deps import ensure_workspace_for_user
from app.models import Workspace, WorkspaceMember


def test_ensure_workspace_creates_once():
    from app.db.session import get_session_factory

    Session = get_session_factory()
    db = Session()
    uid = f"user-{uuid4()}"
    try:
        ctx1 = ensure_workspace_for_user(db, user_id=uid, email="a@example.com")
        ctx2 = ensure_workspace_for_user(db, user_id=uid, email="a@example.com")
        assert ctx1.workspace_id == ctx2.workspace_id
        members = db.query(WorkspaceMember).filter_by(user_id=uid).all()
        assert len(members) == 1
    finally:
        db.query(WorkspaceMember).filter_by(user_id=uid).delete()
        db.query(Workspace).filter(Workspace.id == ctx1.workspace_id).delete()
        db.commit()
        db.close()
