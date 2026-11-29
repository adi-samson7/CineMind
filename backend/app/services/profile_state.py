"""Revision counter that tells caches a user's taste signals changed."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.ml import UserTasteProfile


def get_state(db: Session, user_id: int) -> UserTasteProfile:
    state = db.get(UserTasteProfile, user_id)
    if state is None:
        state = UserTasteProfile(
            user_id=user_id, revision=1, computed_revision=0, profile={}, summary="",
            interaction_count=0,
        )
        db.add(state)
        db.flush()
    return state


def touch(db: Session, user_id: int) -> int:
    state = get_state(db, user_id)
    state.revision += 1
    db.flush()
    return state.revision
