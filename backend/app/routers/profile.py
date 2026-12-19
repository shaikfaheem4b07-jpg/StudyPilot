"""Current user's profile."""
from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.audit import record_audit
from app.deps import CurrentAuth, DbSession
from app.models import Profile
from app.schemas import MeOut, ProfileUpdateRequest

router = APIRouter(prefix="/profile", tags=["profile"])


@router.patch("", response_model=MeOut)
def update_profile(payload: ProfileUpdateRequest, auth: CurrentAuth, db: DbSession):
    profile = db.execute(select(Profile).where(Profile.user_id == auth.user.id)).scalar_one_or_none()
    if profile is None:
        profile = Profile(user_id=auth.user.id)
        db.add(profile)
    profile.display_name = payload.display_name
    record_audit(db, "profile.update", actor_user_id=auth.user.id, entity_type="profile")
    db.commit()
    return MeOut(
        id=auth.user.id,
        email=auth.user.email,
        display_name=profile.display_name,
        created_at=auth.user.created_at,
    )
