"""Turns raw user actions into weighted, recency-aware learning signals.

Rules that matter:

* Explicit opinions (rating, reaction, onboarding choice) outrank behaviour.
  Finishing a title says little; a low rating on a finished title is negative.
* Every title yields exactly one signal built from its *current* state, so
  repeating an action cannot count twice.
* Older signals fade towards a floor instead of vanishing.
* Comments yield small, targeted hints that only gain force when several
  different titles point the same way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

RATING_VALUES = {
    5.0: 1.0, 4.5: 0.85, 4.0: 0.6, 3.5: 0.35, 3.0: 0.05,
    2.5: -0.3, 2.0: -0.6, 1.5: -0.8, 1.0: -1.0, 0.5: -1.0,
}
REACTION_VALUES = {"loved": 1.0, "liked": 0.65, "okay": 0.05, "disliked": -0.9}
ONBOARDING_VALUES = {"love": 0.8, "dislike": -0.8}
STATUS_VALUES = {
    "watched": 0.1, "completed": 0.25, "watching": 0.15, "rewatching": 0.5,
    "dropped": -0.45, "on_hold": 0.0,
}
RECENCY_FLOOR = 0.35


@dataclass
class Interaction:
    """The current state of everything one user did with one title."""

    title_id: int
    rating: float | None = None
    reaction: str | None = None
    onboarding: str | None = None
    interest: str | None = None
    steer: str | None = None
    steer_focus: list[str] = field(default_factory=list)
    favorite: bool = False
    watchlist: bool = False
    status: str | None = None
    watch_count: int = 0
    episode_fraction: float = 0.0
    comments: list[str] = field(default_factory=list)
    review: str = ""
    # Most recent time each kind of action happened.
    timestamps: dict[str, datetime] = field(default_factory=dict)

    @property
    def latest(self) -> datetime | None:
        return max(self.timestamps.values(), default=None)


@dataclass
class Signal:
    title_id: int
    value: float  # strength before recency, in [-1.5, 1.5]
    weight: float  # value after recency weighting
    explicit: bool
    reasons: list[str]
    at: datetime | None

    @property
    def evidence(self) -> float:
        return 1.0 if self.explicit else 0.5


def recency_factor(age_days: float, half_life_days: float) -> float:
    if half_life_days <= 0:
        return 1.0
    return RECENCY_FLOOR + (1 - RECENCY_FLOOR) * 0.5 ** (max(age_days, 0) / half_life_days)


def _explicit_value(item: Interaction) -> tuple[float, list[str]] | None:
    opinions = []  # (value, time, reason)
    if item.rating is not None:
        value = RATING_VALUES.get(item.rating, (item.rating - 3) / 2)
        opinions.append((value, item.timestamps.get("rating"), f"rated {item.rating:g}/5"))
    if item.reaction:
        opinions.append(
            (REACTION_VALUES[item.reaction], item.timestamps.get("reaction"), item.reaction)
        )
    if not opinions:
        if item.onboarding:
            reason = "named as a favourite" if item.onboarding == "love" else "named as disliked"
            return ONBOARDING_VALUES[item.onboarding], [reason]
        return None
    if len(opinions) == 2 and all(o[1] for o in opinions):
        opinions.sort(key=lambda o: o[1], reverse=True)
        value = 0.7 * opinions[0][0] + 0.3 * opinions[1][0]
    else:
        value = sum(o[0] for o in opinions) / len(opinions)
    return value, [o[2] for o in opinions]


def title_signal(
    item: Interaction, now: datetime, half_life_days: float = 180.0
) -> Signal | None:
    explicit = _explicit_value(item)
    reasons: list[str] = []
    if explicit:
        value, reasons = explicit
        if value > 0.2:
            if item.favorite:
                value += 0.3
                reasons.append("favourite")
            if item.watch_count > 1:
                value += 0.2 * min(item.watch_count - 1, 3)
                reasons.append(f"watched {item.watch_count} times")
    else:
        value = 0.0
        if item.favorite:
            value += 0.8
            reasons.append("favourite")
        if item.watchlist:
            value += 0.25
            reasons.append("saved to watchlist")
        if item.status and STATUS_VALUES.get(item.status):
            value += STATUS_VALUES[item.status]
            reasons.append(item.status.replace("_", " "))
        if item.watch_count > 1:
            value += 0.4 * min(item.watch_count - 1, 2)
            reasons.append(f"watched {item.watch_count} times")
        if item.status == "watching" and item.episode_fraction >= 0.5:
            value += 0.15
            reasons.append("more than half watched")
    # Direct steering applies whether or not there is an opinion.
    if item.steer == "more_like_this":
        value += 0.5 if not explicit else 0.2
        reasons.append("asked for more like this")
    elif item.steer == "less_like_this":
        value -= 0.5
        reasons.append("asked for less like this")
    if item.interest and not (explicit and value > 0):
        value -= 0.35
        reasons.append(item.interest.replace("_", " "))

    if not reasons:
        return None
    value = max(-1.5, min(1.5, value))
    at = item.latest
    age = (now - at).total_seconds() / 86400 if at else 0.0
    return Signal(
        item.title_id, value, value * recency_factor(age, half_life_days),
        explicit is not None or item.steer is not None, reasons, at,
    )


# --- comments ----------------------------------------------------------------

_DEGREE = r"(?:too|so|very|really|painfully|way too|extremely)"
# (pattern, feature key, direction). Direction is what the *user* wants.
_COMMENT_RULES: tuple[tuple[str, str, float], ...] = (
    (rf"\b{_DEGREE} slow\b|\bdragged\b|\bdrags\b|\bboring pace\b", "trait:slow_burn", -1.0),
    (r"\b(loved?|enjoyed?|great|perfect) (the )?slow[- ]?burn", "trait:slow_burn", 1.0),
    (rf"\b{_DEGREE} long\b|\boverlong\b|\bbloated\b", "runtime:long", -1.0),
    (r"\b(too much|unnecessary|forced|pointless) (the )?(romance|love (story|angle|triangle))|"
     r"\bromance (was |felt )?(unnecessary|forced|annoying)", "trait:romance_focus", -1.0),
    (r"\bpredictable\b|\bsaw (it|the (twist|ending)) coming\b", "trait:twist", 1.0),
    (r"\b(loved?|great|amazing|brilliant|incredible) (the )?(twists?|plot twist)|"
     r"\bunpredictable\b", "trait:twist", 1.0),
    (r"\b(flat|shallow|weak|thin|poorly (developed|written)) characters?\b|"
     r"\bcharacters? (were|was|felt) (flat|shallow|weak|thin)\b",
     "trait:character_driven", 1.0),
    (r"\b(loved?|great|amazing|deep|complex|brilliant) characters?\b|"
     r"\bcharacter development (was )?(great|excellent|brilliant)",
     "trait:character_driven", 1.0),
    (rf"\b{_DEGREE} (dark|violent|gory|bleak|disturbing)\b", "trait:dark", -1.0),
    (r"\b(loved?|enjoyed?) (the |how )?(dark|bleak|gritty)", "trait:dark", 1.0),
    (rf"\b{_DEGREE} (confusing|convoluted|complicated)\b|\bmade no sense\b",
     "trait:mind_bending", -1.0),
    (r"\b(loved?|enjoyed?) (the )?(complex|mind[- ]?bending|puzzle)", "trait:mind_bending", 1.0),
    (r"\b(loved?|stunning|amazing|beautiful) (the )?atmosphere|\bso atmospheric\b",
     "trait:atmospheric", 1.0),
    (r"\b(hate[ds]?|disliked?) (the )?(ambiguous|open) ending|\bno (real )?ending\b",
     "trait:ambiguous_ending", -1.0),
    (r"\b(loved?|perfect) (the )?(ambiguous|open) ending", "trait:ambiguous_ending", 1.0),
    (r"\b(deeply |really |very )?(moving|emotional|made me cry|heartbreaking)\b",
     "trait:emotional", 1.0),
    (r"\bworld[- ]?building (was )?(great|amazing|incredible|brilliant)|"
     r"\b(loved?|amazing) (the )?world[- ]?building", "trait:worldbuilding", 1.0),
    (r"\b(thought[- ]provoking|philosophical|made me think)\b", "trait:philosophical", 1.0),
)
_COMPILED = [(re.compile(p, re.I), f, d) for p, f, d in _COMMENT_RULES]
_NEGATION = re.compile(r"\b(not|never|n't|hardly|wasn't|isn't|didn't)\s+(\w+\s+){0,2}$", re.I)


def comment_hints(text: str) -> list[tuple[str, float, str]]:
    """Extract ``(feature, direction, quoted phrase)`` hints from free text."""
    found: dict[str, tuple[str, float, str]] = {}
    for pattern, feature, direction in _COMPILED:
        for match in pattern.finditer(text or ""):
            if _NEGATION.search(text[max(0, match.start() - 30) : match.start()]):
                continue  # "not too slow" is not a complaint
            found.setdefault(feature, (feature, direction, match.group(0).strip()))
    return list(found.values())
