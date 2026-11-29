"""Provider-independent metadata structures and vocabulary mapping."""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime

# --- canonical vocabularies ---------------------------------------------------

CANONICAL_GENRES: dict[str, str] = {
    "action": "Action",
    "adventure": "Adventure",
    "animation": "Animation",
    "comedy": "Comedy",
    "crime": "Crime",
    "documentary": "Documentary",
    "drama": "Drama",
    "family": "Family",
    "fantasy": "Fantasy",
    "history": "History",
    "horror": "Horror",
    "music": "Music",
    "mystery": "Mystery",
    "romance": "Romance",
    "science-fiction": "Science Fiction",
    "thriller": "Thriller",
    "war": "War",
    "western": "Western",
    "reality": "Reality",
}

_GENRE_ALIASES: dict[str, tuple[str, ...]] = {
    "sci-fi & fantasy": ("science-fiction", "fantasy"),
    "action & adventure": ("action", "adventure"),
    "war & politics": ("war",),
    "kids": ("family",),
    "children": ("family",),
    "science-fiction": ("science-fiction",),
    "sci-fi": ("science-fiction",),
    "supernatural": ("fantasy",),
    "espionage": ("thriller",),
    "anime": ("animation",),
    "musical": ("music",),
    "biography": ("history",),
    "tv movie": (),
}

LANGUAGE_NAMES: dict[str, str] = {
    "en": "English", "hi": "Hindi", "ko": "Korean", "ja": "Japanese", "ta": "Tamil",
    "te": "Telugu", "ml": "Malayalam", "kn": "Kannada", "bn": "Bengali", "es": "Spanish",
    "fr": "French", "de": "German", "zh": "Mandarin Chinese", "cn": "Cantonese", "it": "Italian",
    "pt": "Portuguese", "ru": "Russian", "mr": "Marathi", "pa": "Punjabi", "gu": "Gujarati",
    "ur": "Urdu", "ar": "Arabic", "tr": "Turkish", "sv": "Swedish", "da": "Danish",
    "no": "Norwegian", "fi": "Finnish", "nl": "Dutch", "pl": "Polish", "th": "Thai",
    "id": "Indonesian", "fa": "Persian", "he": "Hebrew", "el": "Greek", "cs": "Czech",
    "hu": "Hungarian", "ro": "Romanian", "uk": "Ukrainian", "vi": "Vietnamese",
    "tl": "Tagalog", "ms": "Malay", "is": "Icelandic", "sr": "Serbian", "hr": "Croatian",
}
_LANGUAGE_CODES = {name.lower(): code for code, name in LANGUAGE_NAMES.items()} | {
    "mandarin": "zh", "chinese": "zh", "cantonese": "cn", "filipino": "tl",
    "farsi": "fa", "standard chinese": "zh", "hindustani": "hi",
}

COUNTRY_NAMES: dict[str, str] = {
    "US": "United States", "IN": "India", "GB": "United Kingdom", "KR": "South Korea",
    "JP": "Japan", "FR": "France", "DE": "Germany", "ES": "Spain", "IT": "Italy",
    "CN": "China", "HK": "Hong Kong", "TW": "Taiwan", "CA": "Canada", "AU": "Australia",
    "NZ": "New Zealand", "BR": "Brazil", "MX": "Mexico", "AR": "Argentina", "RU": "Russia",
    "SE": "Sweden", "DK": "Denmark", "NO": "Norway", "FI": "Finland", "IS": "Iceland",
    "NL": "Netherlands", "BE": "Belgium", "PL": "Poland", "CZ": "Czechia", "AT": "Austria",
    "CH": "Switzerland", "IE": "Ireland", "TR": "Turkey", "IR": "Iran", "IL": "Israel",
    "TH": "Thailand", "ID": "Indonesia", "PH": "Philippines", "VN": "Vietnam",
    "PK": "Pakistan", "BD": "Bangladesh", "ZA": "South Africa", "NG": "Nigeria",
    "EG": "Egypt", "PT": "Portugal", "GR": "Greece", "HU": "Hungary", "RO": "Romania",
}


def slugify(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")


def search_key(text: str) -> str:
    """Accent- and punctuation-insensitive key used for matching titles."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in stripped.casefold()).split())


def canonical_genres(name: str) -> list[str]:
    key = name.strip().lower()
    if key in _GENRE_ALIASES:
        return list(_GENRE_ALIASES[key])
    slug = slugify(name)
    return [slug] if slug in CANONICAL_GENRES else []


def language_code(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip().lower()
    if value in _LANGUAGE_CODES:
        return _LANGUAGE_CODES[value]
    return value if re.fullmatch(r"[a-z]{2,3}", value) else None


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<\s*(br|/p)\s*/?>", "\n", text, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def positive_int(value) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


# --- normalised records -------------------------------------------------------


@dataclass
class NormalizedCredit:
    person_id: str
    name: str
    profile_url: str | None = None
    known_for: str | None = None
    character: str = ""
    order: int = 999
    job: str = ""
    department: str = ""


@dataclass
class NormalizedCompany:
    company_id: str
    name: str
    logo_url: str | None = None
    origin_country: str | None = None


@dataclass
class NormalizedVideo:
    site: str
    key: str
    name: str = ""
    video_type: str = ""
    official: bool = False


@dataclass
class NormalizedEpisode:
    season_number: int
    episode_number: int
    name: str = ""
    overview: str = ""
    air_date: date | None = None
    runtime: int | None = None
    still_url: str | None = None
    vote_average: float | None = None


@dataclass
class NormalizedSeason:
    season_number: int
    name: str = ""
    overview: str = ""
    air_date: date | None = None
    episode_count: int | None = None
    poster_url: str | None = None
    episodes: list[NormalizedEpisode] = field(default_factory=list)


@dataclass
class NormalizedReview:
    source: str
    review_id: str
    author: str
    content: str
    url: str | None = None
    rating: float | None = None
    published_at: datetime | None = None


@dataclass
class NormalizedStreaming:
    country: str
    provider_name: str
    availability_type: str
    source: str
    logo_url: str | None = None
    link: str | None = None


@dataclass
class NormalizedTitle:
    media_type: str
    provider: str
    external_id: str
    title: str
    original_title: str | None = None
    overview: str = ""
    tagline: str | None = None
    original_language: str | None = None
    release_date: date | None = None
    runtime: int | None = None
    popularity: float | None = None
    popularity_source: str | None = None
    vote_average: float | None = None
    vote_count: int | None = None
    rating_source: str | None = None
    imdb_rating: float | None = None
    imdb_votes: int | None = None
    poster_url: str | None = None
    backdrop_url: str | None = None
    certification: str | None = None
    status: str | None = None
    homepage: str | None = None
    genres: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    external_ids: dict[str, str] = field(default_factory=dict)
    cast: list[NormalizedCredit] = field(default_factory=list)
    crew: list[NormalizedCredit] = field(default_factory=list)
    companies: list[NormalizedCompany] = field(default_factory=list)
    networks: list[tuple[str, str | None]] = field(default_factory=list)
    videos: list[NormalizedVideo] = field(default_factory=list)
    seasons: list[NormalizedSeason] = field(default_factory=list)
    reviews: list[NormalizedReview] = field(default_factory=list)
    similar: list[NormalizedTitle] = field(default_factory=list)
    recommended: list[NormalizedTitle] = field(default_factory=list)
    streaming: list[NormalizedStreaming] = field(default_factory=list)
    # movie-only
    budget: int | None = None
    revenue: int | None = None
    collection_id: str | None = None
    collection_name: str | None = None
    # tv-only
    last_air_date: date | None = None
    next_episode_date: date | None = None
    number_of_seasons: int | None = None
    number_of_episodes: int | None = None
    episode_runtime: int | None = None
    in_production: bool | None = None
    series_type: str | None = None
    detail_level: str = "summary"
