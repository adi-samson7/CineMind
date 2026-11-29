"""Explicit preferences and onboarding."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationFailed
from app.database.base import utcnow
from app.ml.traits import TRAIT_IDS, TRAITS
from app.ml.user_profile_builder import ERA_DECADES, STYLE_TRAITS
from app.models import user as u
from app.models.metadata import Title
from app.providers.metadata_normalizer import (
    CANONICAL_GENRES,
    COUNTRY_NAMES,
    LANGUAGE_NAMES,
)
from app.services import profile_state, title_presenter

CONTENT_TYPES = ("movie", "tv", "both")
RUNTIMES = ("short", "medium", "long")
SERIES = ("limited", "long_running", "completed", "airing")
STYLE_QUESTIONS = [
    ("slow_burn", "Do you enjoy slow-burn storytelling?"),
    ("character_driven", "Do you prefer character-driven stories to plot-driven ones?"),
    ("ambiguous_endings", "Do you enjoy ambiguous endings?"),
    ("dark", "Do you enjoy dark storytelling?"),
    ("imaginative", "Do you prefer imaginative worlds to realistic stories?"),
    ("experimental", "Do you enjoy experimental filmmaking?"),
    ("mainstream", "Do you prefer mainstream titles to lesser-known ones?"),
]


class PreferenceInput(BaseModel):
    content_type: str | None = None
    genres: dict[str, float] | None = None  # slug -> 1 (like) or -1 (avoid)
    languages: list[str] | None = Field(None, max_length=40)
    countries: list[str] | None = Field(None, max_length=60)
    eras: list[str] | None = None
    runtime_preferences: list[str] | None = None
    series_preferences: list[str] | None = None
    style: dict[str, float] | None = None
    taste_description: str | None = Field(None, max_length=1000)
    region: str | None = Field(None, pattern=r"^[A-Za-z]{2}$")

    @field_validator("content_type")
    @classmethod
    def _content(cls, value):
        if value is not None and value not in CONTENT_TYPES:
            raise ValueError("content_type must be movie, tv or both")
        return value

    @field_validator("genres")
    @classmethod
    def _genres(cls, value):
        if value is not None:
            unknown = set(value) - set(CANONICAL_GENRES)
            if unknown:
                raise ValueError(f"unknown genres: {', '.join(sorted(unknown))}")
            if any(not -1 <= v <= 1 for v in value.values()):
                raise ValueError("genre weights must be between -1 and 1")
        return value

    @field_validator("style")
    @classmethod
    def _style(cls, value):
        if value is not None:
            known = {q for q, _ in STYLE_QUESTIONS}
            if set(value) - known or any(not -1 <= v <= 1 for v in value.values()):
                raise ValueError("invalid style answers")
        return value

    @field_validator("eras", "runtime_preferences", "series_preferences")
    @classmethod
    def _choices(cls, value, info):
        allowed = {
            "eras": set(ERA_DECADES), "runtime_preferences": set(RUNTIMES),
            "series_preferences": set(SERIES),
        }[info.field_name]
        if value is not None and set(value) - allowed:
            raise ValueError(f"invalid {info.field_name}")
        return value


class OnboardingInput(PreferenceInput):
    loved_title_ids: list[int] = Field(default_factory=list, max_length=40)
    disliked_title_ids: list[int] = Field(default_factory=list, max_length=40)


class PreferenceService:
    def __init__(self, db: Session, user: u.User):
        self.db = db
        self.user = user

    @staticmethod
    def options() -> dict:
        return {
            "genres": [{"value": k, "label": v} for k, v in CANONICAL_GENRES.items()],
            "languages": [{"value": k, "label": v} for k, v in LANGUAGE_NAMES.items()],
            "countries": [{"value": k, "label": v} for k, v in COUNTRY_NAMES.items()],
            "eras": [
                {"value": k, "label": "Classic cinema (pre-1960)" if k == "classic" else k}
                for k in ERA_DECADES
            ],
            "content_types": [
                {"value": "movie", "label": "Movies"}, {"value": "tv", "label": "TV series"},
                {"value": "both", "label": "Both equally"},
            ],
            "runtimes": [
                {"value": "short", "label": "Short films (under 95 min)"},
                {"value": "medium", "label": "Medium (95–130 min)"},
                {"value": "long", "label": "Long (over 130 min)"},
            ],
            "series": [
                {"value": "limited", "label": "Limited series"},
                {"value": "long_running", "label": "Long-running series"},
                {"value": "completed", "label": "Completed series"},
                {"value": "airing", "label": "Currently airing"},
            ],
            "style_questions": [{"id": q, "question": text} for q, text in STYLE_QUESTIONS],
            "traits": [{"value": t.id, "label": t.label} for t in TRAITS],
        }

    def _rows(self, model):
        return self.db.scalars(select(model).where(model.user_id == self.user.id)).all()

    def get(self) -> dict:
        preference = self.user.preferences
        choices = self._rows(u.OnboardingTitleChoice)
        titles = title_presenter.load_titles(self.db, [c.title_id for c in choices])

        def chosen(sentiment):
            return [
                title_presenter.card_data(titles[c.title_id])
                for c in choices if c.sentiment == sentiment and c.title_id in titles
            ]

        return {
            "content_type": preference.content_type,
            "genres": {r.genre_slug: r.weight for r in self._rows(u.UserGenrePreference)},
            "languages": [r.language_code for r in self._rows(u.UserLanguagePreference)],
            "countries": [r.country_code for r in self._rows(u.UserCountryPreference)],
            "eras": preference.eras,
            "runtime_preferences": preference.runtime_preferences,
            "series_preferences": preference.series_preferences,
            "style": preference.style,
            "trait_overrides": preference.trait_overrides,
            "taste_description": preference.taste_description,
            "region": self.user.profile.region,
            "loved_titles": chosen("love"),
            "disliked_titles": chosen("dislike"),
            "onboarding_completed": self.user.profile.onboarding_completed_at is not None,
        }

    def _replace(self, model, column: str, values: dict[str, float]) -> None:
        self.db.execute(delete(model).where(model.user_id == self.user.id))
        for value, weight in values.items():
            self.db.add(model(user_id=self.user.id, **{column: value}, weight=weight))

    def update(self, body: PreferenceInput) -> dict:
        preference = self.user.preferences
        for name in ("content_type", "eras", "runtime_preferences", "series_preferences",
                     "style"):
            value = getattr(body, name)
            if value is not None:
                setattr(preference, name, value)
        if body.taste_description is not None:
            preference.taste_description = body.taste_description.strip()
        if body.genres is not None:
            self._replace(u.UserGenrePreference, "genre_slug",
                          {k: v for k, v in body.genres.items() if v})
        if body.languages is not None:
            self._replace(u.UserLanguagePreference, "language_code",
                          dict.fromkeys((c.lower()[:8] for c in body.languages), 1.0))
        if body.countries is not None:
            self._replace(u.UserCountryPreference, "country_code",
                          dict.fromkeys((c.upper()[:8] for c in body.countries), 1.0))
        if body.region:
            self.user.profile.region = body.region.upper()
        self.db.flush()
        profile_state.touch(self.db, self.user.id)
        return self.get()

    def complete_onboarding(self, body: OnboardingInput) -> dict:
        loved = list(dict.fromkeys(body.loved_title_ids))
        disliked = list(dict.fromkeys(body.disliked_title_ids))
        if set(loved) & set(disliked):
            raise ValidationFailed("A title cannot be both a favourite and disliked.")
        wanted = loved + disliked
        if wanted:
            found = set(self.db.scalars(select(Title.id).where(Title.id.in_(wanted))))
            if found != set(wanted):
                raise NotFoundError("One of the selected titles was not found.")
        self.db.execute(
            delete(u.OnboardingTitleChoice).where(
                u.OnboardingTitleChoice.user_id == self.user.id
            )
        )
        for sentiment, ids in (("love", loved), ("dislike", disliked)):
            for title_id in ids:
                self.db.add(
                    u.OnboardingTitleChoice(
                        user_id=self.user.id, title_id=title_id, sentiment=sentiment
                    )
                )
        self.update(body)
        self.user.profile.onboarding_completed_at = utcnow()
        return self.get()

    def set_trait_override(self, trait_id: str, verdict: str | None) -> dict:
        if trait_id not in TRAIT_IDS or verdict not in (None, "confirmed", "rejected"):
            raise ValidationFailed("Unknown trait or verdict.")
        overrides = dict(self.user.preferences.trait_overrides or {})
        if verdict is None:
            overrides.pop(trait_id, None)
        else:
            overrides[trait_id] = verdict
        self.user.preferences.trait_overrides = overrides
        profile_state.touch(self.db, self.user.id)
        return {"trait_overrides": overrides}


assert set(STYLE_TRAITS) <= {q for q, _ in STYLE_QUESTIONS}
