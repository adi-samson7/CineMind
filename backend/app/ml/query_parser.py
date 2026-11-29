"""Rule-based extraction of search intent from a sentence (no LLM required)."""

from __future__ import annotations

import difflib
import re
from dataclasses import asdict, dataclass, field
from datetime import date

from app.ml.catalog import Catalog
from app.ml.traits import TRAIT_BY_ID
from app.providers.metadata_normalizer import (
    CANONICAL_GENRES,
    COUNTRY_NAMES,
    LANGUAGE_NAMES,
    search_key,
)


@dataclass
class ParsedQuery:
    text: str
    media_type: str | None = None
    genres: list[str] = field(default_factory=list)
    excluded_genres: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=list)
    non_english: bool = False
    year_min: int | None = None
    year_max: int | None = None
    runtime_min: int | None = None
    runtime_max: int | None = None
    series_kinds: list[str] = field(default_factory=list)
    max_seasons: int | None = None
    traits: list[str] = field(default_factory=list)
    avoid_traits: list[str] = field(default_factory=list)
    underrated: bool = False
    acclaimed: bool = False
    different: bool = False
    similar_to: list[int] = field(default_factory=list)
    similar_titles: list[str] = field(default_factory=list)
    unresolved_reference: str | None = None
    semantic_text: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def chips(self) -> list[str]:
        """Plain description of what was understood, shown to the user."""
        chips = []
        if self.media_type:
            chips.append("Movies" if self.media_type == "movie" else "TV series")
        chips += [CANONICAL_GENRES[g] for g in self.genres]
        chips += [f"No {CANONICAL_GENRES[g].lower()}" for g in self.excluded_genres]
        chips += [f"{LANGUAGE_NAMES.get(c, c)} language" for c in self.languages]
        chips += [COUNTRY_NAMES.get(c, c) for c in self.countries]
        if self.non_english:
            chips.append("International")
        if self.year_min and self.year_max:
            chips.append(f"{self.year_min}–{self.year_max}")
        elif self.year_min:
            chips.append(f"{self.year_min} onwards")
        elif self.year_max:
            chips.append(f"Up to {self.year_max}")
        if self.runtime_max:
            chips.append(f"Under {self.runtime_max} min")
        if self.runtime_min:
            chips.append(f"Over {self.runtime_min} min")
        chips += [k.replace("_", " ").capitalize() + " series" for k in self.series_kinds]
        if self.max_seasons:
            chips.append(f"At most {self.max_seasons} seasons")
        chips += [TRAIT_BY_ID[t].label for t in self.traits]
        chips += [f"Avoid: {TRAIT_BY_ID[t].label.lower()}" for t in self.avoid_traits]
        if self.underrated:
            chips.append("Lesser-known")
        if self.acclaimed:
            chips.append("Acclaimed")
        if self.different:
            chips.append("Outside your usual taste")
        chips += [f"Similar to {t}" for t in self.similar_titles]
        return chips


GENRE_WORDS = {
    r"sci[- ]?fi|science[- ]fiction": ["science-fiction"],
    r"rom[- ]?coms?|romantic comed(y|ies)": ["romance", "comedy"],
    r"thrillers?": ["thriller"], r"myster(y|ies)": ["mystery"], r"crime": ["crime"],
    r"horror|scary": ["horror"], r"documentar(y|ies)": ["documentary"],
    r"animated|animation|anime": ["animation"], r"war": ["war"], r"westerns?": ["western"],
    r"histor(y|ical)|period drama|biopics?": ["history"], r"musicals?": ["music"],
    r"comed(y|ies)|funny": ["comedy"], r"dramas?": ["drama"], r"action": ["action"],
    r"adventures?": ["adventure"], r"fantasy": ["fantasy"], r"family|kids": ["family"],
    r"romantic|romance": ["romance"],
}
TRAIT_WORDS = {
    r"mind[- ]?bending|puzzle": ["mind_bending"],
    r"non[- ]?linear": ["nonlinear"],
    r"unpredictable( endings?)?|twist(s|y|ed)?( endings?)?|surprising endings?": ["twist"],
    r"morally (ambiguous|complex|gr[ae]y)|anti[- ]?hero(es)?": ["morally_complex"],
    r"philosophical|existential": ["philosophical"],
    r"intelligent|smart|cerebral|thought[- ]provoking": ["philosophical", "psychological"],
    r"emotional(ly)?( storytelling)?|moving|heartfelt|tear[- ]?jerker": ["emotional"],
    r"visual(ly)?( stunning| spectacle| effects)?|spectacle|spectacular": ["spectacle"],
    r"world[- ]?building": ["worldbuilding"],
    r"slow[- ]?burn(ing)?": ["slow_burn"],
    r"fast[- ]?paced|action[- ]packed": ["fast_paced"],
    r"ambiguous endings?|open endings?": ["ambiguous_ending"],
    r"dark|gritty|bleak": ["dark"],
    r"light[- ]?hearted|feel[- ]good|uplifting|wholesome|cheerful": ["light"],
    r"character[- ]driven|(excellent|great|strong|good|deep) character( development|s)?|"
    r"character development|character stud(y|ies)": ["character_driven"],
    r"psychological(ly)?": ["psychological"],
    r"ensemble": ["ensemble"], r"realistic|grounded|true stor(y|ies)": ["grounded"],
    r"surreal|imaginative": ["imaginative"], r"experimental|art[- ]?house": ["experimental"],
    r"atmospheric|moody": ["atmospheric"],
    r"detective|investigation|whodunn?it": ["investigation"],
}
LANGUAGE_WORDS = {
    "korean": "ko", "japanese": "ja", "hindi": "hi", "tamil": "ta", "telugu": "te",
    "malayalam": "ml", "kannada": "kn", "bengali": "bn", "marathi": "mr", "punjabi": "pa",
    "spanish": "es", "french": "fr", "german": "de", "italian": "it", "mandarin": "zh",
    "chinese": "zh", "cantonese": "cn", "russian": "ru", "turkish": "tr", "swedish": "sv",
    "danish": "da", "norwegian": "no", "thai": "th", "portuguese": "pt", "persian": "fa",
    "english": "en", "bollywood": "hi", "tollywood": "te", "kollywood": "ta",
    "mollywood": "ml",
}
COUNTRY_WORDS = {
    "indian": "IN", "india": "IN", "american": "US", "hollywood": "US", "british": "GB",
    "australian": "AU", "canadian": "CA", "brazilian": "BR", "mexican": "MX",
    "iranian": "IR", "irish": "IE", "polish": "PL", "dutch": "NL", "belgian": "BE",
    "icelandic": "IS", "nigerian": "NG", "hong kong": "HK", "taiwanese": "TW",
}
EUROPE = ["GB", "FR", "DE", "ES", "IT", "SE", "DK", "NO", "FI", "IS", "NL", "BE", "PL",
          "CZ", "AT", "CH", "IE", "PT", "GR", "HU", "RO"]
_NEGATORS = r"\b(?:no|not|without|less|avoid|except|isn'?t|nothing)\s+(?:\w+\s+){0,1}?"


def _word(pattern: str) -> str:
    return rf"\b(?:{pattern})\b"


def match_reference(catalog: Catalog, phrase: str) -> int | None:
    """Resolve a title mentioned in a query, preferring popular exact matches."""
    key = search_key(phrase)
    if not key:
        return None
    exact, prefix, keys = [], [], {}
    for position, item in enumerate(catalog.items):
        name = search_key(item.title)
        keys.setdefault(name, position)
        if name == key:
            exact.append(position)
        elif name.startswith(key + " ") and len(key) >= 4:
            prefix.append(position)
    for group in (exact, prefix):
        if group:
            return max(group, key=lambda p: catalog.popularity[p])
    close = difflib.get_close_matches(key, keys.keys(), n=1, cutoff=0.86)
    return keys[close[0]] if close else None


def parse_query(text: str, catalog: Catalog | None = None, today: date | None = None
                ) -> ParsedQuery:
    today = today or date.today()
    query = ParsedQuery(text=text.strip())
    working = " " + text.lower().replace("’", "'") + " "

    def consume(pattern: str):
        nonlocal working
        match = re.search(pattern, working)
        if match:
            working = working[: match.start()] + " " + working[match.end():]
        return match

    # Referenced titles first so their words are not read as genres.
    reference = re.search(
        r"\b(?:similar to|in the style of|reminiscent of|(?:movies?|films?|shows?|series|"
        r"something|anything) like|like)\s+(.+?)(?=\s+(?:but|with|and|from|after|before|that|"
        r"only)\b|[,.;!?]|\s*$)",
        working,
    )
    if reference:
        phrase = reference.group(1).strip(" \"'")
        if re.fullmatch(r"(my|the) (favou?rites?|ones i (like|love))", phrase):
            working = working.replace(reference.group(0), " ")
        elif catalog is not None:
            position = match_reference(catalog, phrase)
            if position is None:
                query.unresolved_reference = phrase
            else:
                query.similar_to = [catalog.items[position].id]
                query.similar_titles = [catalog.items[position].title]
                working = working.replace(reference.group(0), " ")

    if consume(r"completely different|something different|outside my (comfort zone|usual)|"
               r"different from what i|surprise me|never (watch|seen) before"):
        query.different = True
    if consume(_word(r"under[- ]?rated|hidden gems?|lesser[- ]known|obscure|overlooked|"
                     r"under the radar")):
        query.underrated = True
    if consume(_word(r"(critically )?acclaimed|top[- ]rated|highly rated|best|masterpieces?|"
                     r"award[- ]winning")):
        query.acclaimed = True

    if consume(_word(r"limited[- ]series|mini[- ]?series")):
        query.media_type, query.series_kinds = "tv", ["limited"]
    if re.search(_word(r"(completed|finished|concluded) (tv )?(series|shows?)"), working):
        query.series_kinds.append("completed")
        query.media_type = "tv"
    if re.search(r"\bsatisfying (end|ending|conclusion)", working):
        consume(r"satisfying (end|ending|conclusion)")
        query.avoid_traits.append("ambiguous_ending")
        if re.search(_word(r"series|shows?"), working):
            query.series_kinds.append("completed")

    tv = re.search(_word(r"tv|series|shows?|sitcoms?|k[- ]?dramas?"), working)
    movie = re.search(_word(r"movies?|films?|cinema"), working)
    if tv and not movie:
        query.media_type = "tv"
    elif movie and not tv:
        query.media_type = query.media_type or "movie"
    if re.search(_word(r"k[- ]?dramas?"), working):
        query.languages.append("ko")

    # Years.
    if match := consume(r"between\s+((?:19|20)\d\d)\s+(?:and|to|-)\s+((?:19|20)\d\d)"):
        query.year_min, query.year_max = sorted((int(match[1]), int(match[2])))
    if match := consume(r"(?:after|newer than)\s+((?:19|20)\d\d)"):
        query.year_min = int(match[1]) + 1
    if match := consume(r"(?:since|from)\s+((?:19|20)\d\d)(?!s)\s*(?:onwards?)?"):
        query.year_min = int(match[1])
    if match := consume(r"(?:before|older than)\s+((?:19|20)\d\d)"):
        query.year_max = int(match[1]) - 1
    if match := consume(r"\b(?:the\s+)?((?:19|20)?\d0)'?s\b"):
        raw = int(match[1])
        decade = raw if raw > 1000 else (1900 + raw if raw >= 30 else 2000 + raw)
        query.year_min, query.year_max = decade, decade + 9
    if match := consume(r"\b(?:in|of|released in)\s+((?:19|20)\d\d)\b"):
        query.year_min = query.year_max = int(match[1])
    if consume(_word(r"recent|new(est)?|latest")) and not query.year_min:
        query.year_min = today.year - 2
    if consume(_word(r"classics?|old(er)? (movies|films)")) and not query.year_max:
        query.year_max = 1985

    # Length.
    if match := consume(r"(?:under|less than|shorter than|at most|max(?:imum)?)\s+"
                        r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h\b|minutes?|mins?)"):
        factor = 60 if match[2].startswith("h") else 1
        query.runtime_max = int(float(match[1]) * factor)
    if match := consume(r"(?:over|more than|longer than|at least)\s+(\d+(?:\.\d+)?)\s*"
                        r"(hours?|hrs?|h\b|minutes?|mins?)"):
        factor = 60 if match[2].startswith("h") else 1
        query.runtime_min = int(float(match[1]) * factor)
    if consume(_word(r"short|quick")):
        if query.media_type == "tv":
            query.max_seasons = query.max_seasons or 2
        else:
            query.runtime_max = query.runtime_max or 100
    if consume(_word(r"long|epic length|lengthy")) and query.media_type != "tv":
        query.runtime_min = query.runtime_min or 140

    for word, code in LANGUAGE_WORDS.items():
        if consume(_word(word)) and code not in query.languages:
            query.languages.append(code)
    for word, code in COUNTRY_WORDS.items():
        if consume(_word(word)):
            query.countries.append(code)
    if consume(_word(r"european|europe")):
        query.countries += EUROPE
    if consume(_word(r"international|foreign|world cinema|non[- ]english")):
        query.non_english = True

    for pattern, traits in TRAIT_WORDS.items():
        if consume(_NEGATORS + rf"(?:{pattern})\b"):
            query.avoid_traits += [t for t in traits if t not in query.avoid_traits]
        elif consume(_word(pattern)):
            query.traits += [t for t in traits if t not in query.traits]
    for pattern, genres in GENRE_WORDS.items():
        if consume(_NEGATORS + rf"(?:{pattern})\b"):
            query.excluded_genres += [g for g in genres if g not in query.excluded_genres]
        elif consume(_word(pattern)):
            query.genres += [g for g in genres if g not in query.genres]

    filler = (r"\b(find|me|recommend|suggest|show|some|a|an|the|i|want|to|watch|movies?|films?|"
              r"series|shows?|tv|with|that|are|is|of|and|but|more|something|please|released|"
              r"endings?|from|for|my|in)\b")
    residual = " ".join(re.sub(filler, " ", re.sub(r"[^\w\s'-]", " ", working)).split())
    described = [TRAIT_BY_ID[t].prototype for t in query.traits]
    query.semantic_text = " ".join([text.strip() if len(residual) > 2 else "", *described]).strip()
    return query
