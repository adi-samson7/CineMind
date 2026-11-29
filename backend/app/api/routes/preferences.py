from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import DB, CurrentUser
from app.services.preference_service import OnboardingInput, PreferenceInput, PreferenceService

router = APIRouter(prefix="/preferences", tags=["preferences"])


class TraitVerdict(BaseModel):
    verdict: str | None = None


@router.get("/options")
def options(user: CurrentUser) -> dict:
    return PreferenceService.options()


@router.get("")
def get_preferences(user: CurrentUser, db: DB) -> dict:
    return PreferenceService(db, user).get()


@router.put("")
def update_preferences(body: PreferenceInput, user: CurrentUser, db: DB) -> dict:
    return PreferenceService(db, user).update(body)


@router.post("/onboarding")
def onboarding(body: OnboardingInput, user: CurrentUser, db: DB) -> dict:
    return PreferenceService(db, user).complete_onboarding(body)


@router.put("/traits/{trait_id}")
def trait_override(trait_id: str, body: TraitVerdict, user: CurrentUser, db: DB) -> dict:
    return PreferenceService(db, user).set_trait_override(trait_id, body.verdict)
