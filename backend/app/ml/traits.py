"""Narrative and stylistic traits: what a title is *like*, beyond its genres.

A trait score combines independent evidence with a noisy-OR:
keyword matches (strong), description and review wording (medium), semantic
closeness to a prototype description (medium) and genre priors (weak, and never
sufficient on their own).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from app.ml.features import TitleRecord

PRESENT = 0.45
METHOD_VERSION = "traits-v1"


@dataclass(frozen=True)
class Trait:
    id: str
    label: str
    phrase: str  # completes "You enjoy ..."
    pattern: str
    prototype: str
    genres: tuple[tuple[str, float], ...] = ()


TRAITS: tuple[Trait, ...] = (
    Trait("mind_bending", "Mind-bending puzzles", "mind-bending, puzzle-like stories",
          r"mind[- ]?bending|time loop|time travel|parallel (universe|world)|dream within|"
          r"alternate (reality|timeline)|paradox|simulat(ed|ion) reality|memory loss|amnesia",
          "A mind-bending story that questions reality, time and memory and rewards careful "
          "attention.", (("science-fiction", .12), ("mystery", .1))),
    Trait("nonlinear", "Nonlinear storytelling", "nonlinear storytelling",
          r"non[- ]?linear|multiple timelines|reverse (order|chronolog)|flashbacks?|"
          r"interwoven (stor|timeline)|across (decades|generations|timelines)|anthology",
          "The narrative jumps between multiple timelines, told out of chronological order."),
    Trait("morally_complex", "Morally ambiguous characters", "morally ambiguous characters",
          r"anti[- ]?hero|morally|moral (dilemma|ambig)|corrupt(ion)?|redemption|vigilante|"
          r"double life|betray|revenge|drug (lord|kingpin|trade)|con artist",
          "Morally ambiguous characters make troubling choices where right and wrong blur.",
          (("crime", .15),)),
    Trait("philosophical", "Philosophical ideas", "stories built on philosophical ideas",
          r"philosoph|existential|consciousness|meaning of|free will|artificial intelligence|"
          r"humanity|metaphysic|faith|mortality|identity",
          "A thoughtful, intellectually ambitious work exploring philosophical questions about "
          "existence, consciousness and humanity.", (("science-fiction", .1),)),
    Trait("emotional", "Emotional storytelling", "emotionally powerful stories",
          r"grief|loss of|bond between|father and|mother and|heart(felt|breaking|warming)|"
          r"coming[- ]of[- ]age|friendship|sacrifice|reconcil|terminal(ly)? ill|tragedy|family",
          "A deeply moving, emotional story about love, loss and family bonds.",
          (("drama", .12), ("romance", .1))),
    Trait("spectacle", "Visual spectacle", "large-scale visual spectacle",
          r"superhero|blockbuster|epic (battle|adventure)|visual effects|imax|3d film|"
          r"alien invasion|disaster|monster|giant|space (battle|opera)|spectac",
          "A big-budget spectacle with huge action set pieces and dazzling visual effects.",
          (("action", .15), ("adventure", .15), ("science-fiction", .08))),
    Trait("worldbuilding", "Complex world-building", "richly built worlds",
          r"dystopia|post[- ]?apocalyp|fantasy world|kingdoms?|empire|galaxy|mytholog|"
          r"fictional (world|universe)|cyberpunk|magic(al)? (world|system)|saga|planet",
          "An intricate fictional world with its own history, politics, rules and cultures.",
          (("fantasy", .15), ("science-fiction", .12))),
    Trait("slow_burn", "Slow-burn pacing", "slow-burn storytelling",
          r"slow[- ]?burn|meditative|contemplative|quiet(ly)?|unhurried|slow cinema|"
          r"gradually (unravel|reveal|descend)|slowly (unravel|reveal|descend)",
          "A patient, slow-burning story where tension builds gradually through quiet moments."),
    Trait("fast_paced", "Fast-paced action", "fast-paced action",
          r"action[- ]packed|high[- ]octane|heist|chase|assassin|martial arts|mercenar|"
          r"shoot[- ]?out|race against|hostage|explosive",
          "A relentless, fast-paced thrill ride full of chases and fights.",
          (("action", .25),)),
    Trait("twist", "Unpredictable twists", "unpredictable twists",
          r"twist|unexpected|shocking (reveal|secret|truth)|nothing is (as|what)|"
          r"whodunit|deception|conspiracy|hidden truth|secrets? (are|is) revealed",
          "A suspenseful story full of surprising twists and a shocking final revelation.",
          (("mystery", .15), ("thriller", .1))),
    Trait("ambiguous_ending", "Open or ambiguous endings", "open, ambiguous endings",
          r"ambiguous|open[- ]ended|unresolved|enigmatic|left to interpretation|surreal",
          "An enigmatic story with an ambiguous ending that is left open to interpretation."),
    Trait("dark", "Dark tone", "dark storytelling",
          r"\bdark\b|neo[- ]noir|film noir|serial killer|murder|brutal|bleak|disturbing|"
          r"violence|kidnap|torture|abduct|suicide|gritty|macabre",
          "A dark, grim and disturbing story about violence, crime and despair.",
          (("horror", .2), ("crime", .12), ("thriller", .08))),
    Trait("light", "Light-hearted tone", "light-hearted, feel-good stories",
          r"feel[- ]good|hilarious|romantic comedy|slapstick|wholesome|charming|uplifting|"
          r"buddy comedy|sitcom|misadventure|heartwarming",
          "A cheerful, light-hearted and funny feel-good story.",
          (("comedy", .3), ("family", .2))),
    Trait("character_driven", "Character-driven drama", "character-driven storytelling",
          r"character (study|driven)|portrait of|struggles? (with|to)|inner (life|turmoil)|"
          r"life of|self[- ]discovery|midlife|relationship between|biographical",
          "An intimate character study focused on a person's inner life and relationships.",
          (("drama", .18),)),
    Trait("psychological", "Psychological depth", "psychologically complex stories",
          r"psycholog|obsess|paranoi|sanity|mental (illness|health|institution)|trauma|"
          r"psychiatr|manipulat|delusion|hallucinat|insomnia|identity disorder",
          "A psychological story about obsession, paranoia, trauma and a fracturing mind.",
          (("thriller", .1),)),
    Trait("ensemble", "Ensemble casts", "ensemble casts",
          r"ensemble|group of (friends|strangers|people)|a team of|interconnected|"
          r"several (families|characters|lives)|residents of",
          "An ensemble story following many interconnected characters."),
    Trait("grounded", "Grounded realism", "grounded, realistic stories",
          r"based on (a |the )?(true|real)|true story|real[- ]life|biograph|docudrama|"
          r"social (realis|issue|drama)|neorealis|everyday life|inspired by (actual|real)",
          "A realistic, grounded story about real people and everyday life, inspired by true "
          "events.", (("documentary", .3), ("history", .2))),
    Trait("imaginative", "Imaginative settings", "imaginative worlds",
          r"surreal|magic|supernatural|fantas(y|tical)|dream world|other(world| dimension)|"
          r"talking animals|futuristic|whimsical|fairy tale",
          "A wildly imaginative story set in fantastical and surreal worlds.",
          (("fantasy", .25), ("animation", .2), ("science-fiction", .1))),
    Trait("experimental", "Experimental filmmaking", "experimental, unconventional filmmaking",
          r"experimental|avant[- ]garde|art[- ]?house|surrealis|single[- ]take|one[- ]shot|"
          r"found footage|unconventional|silent film|black[- ]and[- ]white",
          "An experimental art-house work with unconventional form and bold visual style."),
    Trait("romance_focus", "Romance-centred plots", "romance-centred stories",
          r"romance|romantic|love (story|triangle|affair)|falls? in love|wedding|marriage",
          "A romantic love story about two people falling in love.", (("romance", .45),)),
    Trait("atmospheric", "Atmospheric mood", "atmospheric storytelling",
          r"atmospher|haunting|gothic|noir|remote (town|island|village)|isolat|eerie|"
          r"small town|fog|wilderness|lighthouse",
          "A richly atmospheric, haunting story set in an isolated and eerie place."),
    Trait("investigation", "Mystery and investigation", "intricate mysteries",
          r"detective|investigat|disappearance|missing (child|girl|boy|person|woman)|"
          r"solve (the|a) (case|murder|mystery)|cold case|forensic|clues",
          "Investigators piece together clues to solve a complex mystery or disappearance.",
          (("mystery", .22), ("crime", .1))),
)
TRAIT_IDS = [t.id for t in TRAITS]
TRAIT_BY_ID = {t.id: t for t in TRAITS}
_PATTERNS = {t.id: re.compile(t.pattern, re.I) for t in TRAITS}


def score_traits(
    item: TitleRecord,
    review_texts: list[str] | None = None,
    semantic: dict[str, float] | None = None,
) -> tuple[dict[str, float], dict[str, list[str]]]:
    """Return ``(scores, evidence)`` for traits with any meaningful support."""
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}
    keywords = " | ".join(item.keywords + [g.lower() for g in item.genre_names])
    description = item.overview or ""
    for trait in TRAITS:
        pattern = _PATTERNS[trait.id]
        remaining, reasons = 1.0, []
        keyword_hits = list(dict.fromkeys(m.group(0).lower() for m in pattern.finditer(keywords)))
        for hit in keyword_hits[:3]:
            remaining *= 0.5
            reasons.append(f"theme: {hit}")
        text_hits = [
            h for h in dict.fromkeys(m.group(0).lower() for m in pattern.finditer(description))
            if h not in keyword_hits
        ]
        for hit in text_hits[:3]:
            remaining *= 0.72
            reasons.append(f"description mentions “{hit}”")
        if review_texts:
            mentions = sum(bool(pattern.search(t)) for t in review_texts)
            if mentions >= 2 and mentions / len(review_texts) >= 0.2:
                remaining *= 0.75
                reasons.append(f"mentioned in {mentions} reviews")
        closeness = (semantic or {}).get(trait.id, 0.0)
        if closeness > 0:
            remaining *= 1 - 0.55 * closeness
            if closeness >= 0.35:
                reasons.append("story reads like this trait")
        textual = remaining < 1.0
        for genre, prior in trait.genres:
            if genre in item.genres:
                remaining *= 1 - prior
        score = 1 - remaining
        if not textual:  # genre alone can only hint
            score = min(score, PRESENT - 0.1)
        if score >= 0.2:
            scores[trait.id] = round(float(score), 3)
            if reasons:
                evidence[trait.id] = reasons[:4]
    return scores, evidence


def semantic_trait_closeness(
    title_vectors: np.ndarray, prototype_vectors: np.ndarray, reference: np.ndarray
) -> list[dict[str, float]]:
    """Closeness in [0, 1]: how unusually near a title is to each prototype.

    ``reference`` supplies the catalogue distribution so that only titles well
    above the typical similarity for that prototype receive credit.
    """
    if not len(title_vectors):
        return []
    base = reference @ prototype_vectors.T
    mean, std = base.mean(axis=0), base.std(axis=0) + 1e-6
    similarity = title_vectors @ prototype_vectors.T
    closeness = np.clip(((similarity - mean) / std - 1.3) / 1.7, 0, 1)
    closeness[similarity < 0.22] = 0  # far in absolute terms, whatever the rank
    return [
        {t: float(v) for t, v in zip(TRAIT_IDS, row, strict=True) if v > 0} for row in closeness
    ]
