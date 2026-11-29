"""Aspect extraction: which parts of a title a clause talks about.

Only clauses that mention an aspect produce a sentiment for it.
"""

from __future__ import annotations

import re

ASPECTS: dict[str, tuple[str, str]] = {
    "story": ("Story", r"story(line)?s?|plot(line)?s?|narrative|premise|storytelling"),
    "screenplay": ("Screenplay", r"screenplay|script(ed)?|writing|written"),
    "acting": ("Acting",
               r"acting|performances?|actors?|actress(es)?|cast(ing)?|portray(al|ed|s)"),
    "direction": ("Direction", r"direction|director|directed|directing|film[- ]?making"),
    "cinematography": ("Cinematography",
                       r"cinematography|camera ?work|camera|visuals?|photography|"
                       r"shots|framing|beautifully shot"),
    "music": ("Music", r"music(al score)?|soundtrack|songs?|background score|the score|"
                       r"score by"),
    "visual_effects": ("Visual effects",
                       r"(special|visual|practical) effects|effects|cgi|vfx|animation"),
    "pacing": ("Pacing", r"pacing|paced?|slow(ly|[- ]moving|[- ]paced)?|drags?|dragg(ed|ing)|"
                         r"rushed|tedious|runtime|overlong|too long"),
    "characters": ("Character development",
                   r"characters?|character (development|arcs?|work)|protagonists?|"
                   r"antagonists?|villain"),
    "ending": ("Ending", r"ending|finale|conclusion|climax|third act|final (act|scene)"),
    "dialogue": ("Dialogue", r"dialog(ue)?s?|one[- ]liners|conversations"),
    "world_building": ("World-building",
                       r"world[- ]?building|universe|lore|mythology|the setting"),
}
_PATTERNS = {key: re.compile(rf"\b(?:{pattern})\b", re.I) for key, (_, pattern) in ASPECTS.items()}


def aspect_label(key: str) -> str:
    return ASPECTS[key][0]


def find_aspects(text: str) -> list[str]:
    return [key for key, pattern in _PATTERNS.items() if pattern.search(text)]


EMOTIONS: dict[str, str] = {
    "tense": r"tense|gripping|suspense(ful)?|thrilling|edge of (my|your) seat|nail[- ]?biting",
    "moving": r"moving|touching|emotional|heart(felt|breaking|warming)|cried|tears",
    "funny": r"funny|hilarious|laugh(ed|ing|s)?|witty",
    "unsettling": r"disturbing|creepy|terrifying|scary|horrifying|haunting",
    "awe-inspiring": r"stunning|breathtaking|spectacular|gorgeous|awe[- ]inspiring|epic",
    "thought-provoking": r"thought[- ]provoking|made me think|profound|philosophical",
    "confusing": r"confus(ing|ed)|convoluted|incoherent",
    "boring": r"boring|dull|tedious|yawn",
    "disappointing": r"disappoint(ing|ed|ment)|let[- ]?down|underwhelming|wasted",
}
_EMOTION_PATTERNS = {k: re.compile(rf"\b(?:{v})\b", re.I) for k, v in EMOTIONS.items()}
EXPECTATION = re.compile(
    r"\b(expect(ed|ing|ations?)?|hoped?|hyped?|thought it would|was looking forward)\b", re.I
)


def find_emotions(text: str) -> list[str]:
    return [k for k, pattern in _EMOTION_PATTERNS.items() if pattern.search(text)]
