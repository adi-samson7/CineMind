from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UTCDateTime, utcnow


def title_fk(**kwargs):
    return mapped_column(ForeignKey("titles.id", ondelete="CASCADE"), **kwargs)


class Title(Base, TimestampMixin):
    __tablename__ = "titles"
    __table_args__ = (
        Index("ix_titles_type_popularity", "media_type", "popularity"),
        Index("ix_titles_type_release", "media_type", "release_date"),
        Index("ix_titles_type_rating", "media_type", "vote_average"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    media_type: Mapped[str] = mapped_column(String(8), nullable=False)  # "movie" | "tv"
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    original_title: Mapped[str | None] = mapped_column(String(500))
    search_title: Mapped[str] = mapped_column(String(500), index=True, default="")
    overview: Mapped[str] = mapped_column(Text, default="")
    tagline: Mapped[str | None] = mapped_column(String(500))
    original_language: Mapped[str | None] = mapped_column(String(8), index=True)
    release_date: Mapped[date | None] = mapped_column(Date)
    release_year: Mapped[int | None] = mapped_column(Integer, index=True)
    runtime_minutes: Mapped[int | None] = mapped_column(Integer)
    popularity: Mapped[float] = mapped_column(Float, default=0.0)
    popularity_source: Mapped[str | None] = mapped_column(String(20))
    vote_average: Mapped[float | None] = mapped_column(Float)  # 0-10, provider rating
    vote_count: Mapped[int | None] = mapped_column(Integer)
    rating_source: Mapped[str | None] = mapped_column(String(20))
    imdb_rating: Mapped[float | None] = mapped_column(Float)
    imdb_votes: Mapped[int | None] = mapped_column(Integer)
    poster_url: Mapped[str | None] = mapped_column(String(600))
    backdrop_url: Mapped[str | None] = mapped_column(String(600))
    certification: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str | None] = mapped_column(String(40))
    homepage: Mapped[str | None] = mapped_column(String(600))
    primary_provider: Mapped[str] = mapped_column(String(20), nullable=False)
    detail_level: Mapped[str] = mapped_column(String(10), default="summary")  # summary | full
    details_fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    artwork: Mapped[TitleArtwork | None] = relationship(
        uselist=False, cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )
    movie: Mapped[Movie | None] = relationship(
        uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )
    tv_show: Mapped[TVShow | None] = relationship(
        uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )
    genres: Mapped[list[Genre]] = relationship(secondary="title_genres", lazy="selectin")
    countries: Mapped[list[TitleCountry]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )
    keywords: Mapped[list[Keyword]] = relationship(secondary="title_keywords")
    external_ids: Mapped[list[TitleExternalId]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )
    cast: Mapped[list[TitleCast]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="TitleCast.cast_order"
    )
    crew: Mapped[list[TitleCrew]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )
    companies: Mapped[list[ProductionCompany]] = relationship(
        secondary="title_production_companies"
    )
    networks: Mapped[list[Network]] = relationship(secondary="title_networks")
    videos: Mapped[list[TitleVideo]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )
    seasons: Mapped[list[Season]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Season.season_number"
    )


    @property
    def display_poster_url(self) -> str | None:
        """TMDB artwork first, then whatever the metadata provider supplied."""
        return (self.artwork and self.artwork.poster_url) or self.poster_url

    @property
    def display_backdrop_url(self) -> str | None:
        return (self.artwork and self.artwork.backdrop_url) or self.backdrop_url


class TitleArtwork(Base):
    """TMDB image links, kept apart so the provider's own artwork stays as a fallback."""

    __tablename__ = "title_artwork"

    title_id: Mapped[int] = title_fk(primary_key=True)
    poster_url: Mapped[str | None] = mapped_column(String(600))
    backdrop_url: Mapped[str | None] = mapped_column(String(600))
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)


class Movie(Base):
    __tablename__ = "movies"

    title_id: Mapped[int] = title_fk(primary_key=True)
    budget: Mapped[int | None] = mapped_column(BigInteger)
    revenue: Mapped[int | None] = mapped_column(BigInteger)
    collection_id: Mapped[str | None] = mapped_column(String(40))
    collection_name: Mapped[str | None] = mapped_column(String(300))


class TVShow(Base):
    __tablename__ = "tv_shows"

    title_id: Mapped[int] = title_fk(primary_key=True)
    last_air_date: Mapped[date | None] = mapped_column(Date)
    next_episode_date: Mapped[date | None] = mapped_column(Date)
    number_of_seasons: Mapped[int | None] = mapped_column(Integer)
    number_of_episodes: Mapped[int | None] = mapped_column(Integer)
    episode_runtime: Mapped[int | None] = mapped_column(Integer)
    in_production: Mapped[bool | None] = mapped_column()
    series_type: Mapped[str | None] = mapped_column(String(40))


class Season(Base):
    __tablename__ = "seasons"
    __table_args__ = (UniqueConstraint("title_id", "season_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    season_number: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(300), default="")
    overview: Mapped[str] = mapped_column(Text, default="")
    air_date: Mapped[date | None] = mapped_column(Date)
    episode_count: Mapped[int | None] = mapped_column(Integer)
    poster_url: Mapped[str | None] = mapped_column(String(600))
    episodes_fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    episodes: Mapped[list[Episode]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Episode.episode_number"
    )


class Episode(Base):
    __tablename__ = "episodes"
    __table_args__ = (UniqueConstraint("season_id", "episode_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[int] = mapped_column(
        ForeignKey("seasons.id", ondelete="CASCADE"), index=True
    )
    title_id: Mapped[int] = title_fk(index=True)
    season_number: Mapped[int] = mapped_column(Integer)
    episode_number: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(500), default="")
    overview: Mapped[str] = mapped_column(Text, default="")
    air_date: Mapped[date | None] = mapped_column(Date)
    runtime_minutes: Mapped[int | None] = mapped_column(Integer)
    still_url: Mapped[str | None] = mapped_column(String(600))
    vote_average: Mapped[float | None] = mapped_column(Float)


class Genre(Base):
    __tablename__ = "genres"
    __table_args__ = (UniqueConstraint("slug", "media_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    slug: Mapped[str] = mapped_column(String(40), index=True)
    media_type: Mapped[str] = mapped_column(String(8))
    # Canonical slugs this provider genre maps to, e.g. "Sci-Fi & Fantasy" -> two.
    canonical: Mapped[list] = mapped_column(JSON, default=list)


class TitleGenre(Base):
    __tablename__ = "title_genres"

    title_id: Mapped[int] = title_fk(primary_key=True)
    genre_id: Mapped[int] = mapped_column(
        ForeignKey("genres.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class TitleCountry(Base):
    __tablename__ = "title_countries"

    title_id: Mapped[int] = title_fk(primary_key=True)
    country_code: Mapped[str] = mapped_column(String(8), primary_key=True, index=True)


class Person(Base, TimestampMixin):
    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("provider", "provider_person_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300), index=True)
    provider: Mapped[str] = mapped_column(String(20))
    provider_person_id: Mapped[str] = mapped_column(String(60))
    profile_url: Mapped[str | None] = mapped_column(String(600))
    known_for: Mapped[str | None] = mapped_column(String(60))


class TitleCast(Base):
    __tablename__ = "title_cast"
    __table_args__ = (UniqueConstraint("title_id", "person_id", "character"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    person_id: Mapped[int] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), index=True
    )
    character: Mapped[str] = mapped_column(String(300), default="")
    cast_order: Mapped[int] = mapped_column(Integer, default=999)

    person: Mapped[Person] = relationship(lazy="joined")


class TitleCrew(Base):
    __tablename__ = "title_crew"
    __table_args__ = (UniqueConstraint("title_id", "person_id", "job"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    person_id: Mapped[int] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), index=True
    )
    job: Mapped[str] = mapped_column(String(80))
    department: Mapped[str] = mapped_column(String(80), default="")

    person: Mapped[Person] = relationship(lazy="joined")


class ProductionCompany(Base):
    __tablename__ = "production_companies"
    __table_args__ = (UniqueConstraint("provider", "provider_company_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    provider: Mapped[str] = mapped_column(String(20))
    provider_company_id: Mapped[str] = mapped_column(String(60))
    logo_url: Mapped[str | None] = mapped_column(String(600))
    origin_country: Mapped[str | None] = mapped_column(String(8))


class TitleProductionCompany(Base):
    __tablename__ = "title_production_companies"

    title_id: Mapped[int] = title_fk(primary_key=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("production_companies.id", ondelete="CASCADE"), primary_key=True
    )


class Network(Base):
    __tablename__ = "networks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    logo_url: Mapped[str | None] = mapped_column(String(600))


class TitleNetwork(Base):
    __tablename__ = "title_networks"

    title_id: Mapped[int] = title_fk(primary_key=True)
    network_id: Mapped[int] = mapped_column(
        ForeignKey("networks.id", ondelete="CASCADE"), primary_key=True
    )


class Keyword(Base):
    __tablename__ = "keywords"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True)


class TitleKeyword(Base):
    __tablename__ = "title_keywords"

    title_id: Mapped[int] = title_fk(primary_key=True)
    keyword_id: Mapped[int] = mapped_column(
        ForeignKey("keywords.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class TitleExternalId(Base):
    __tablename__ = "title_external_ids"
    __table_args__ = (
        UniqueConstraint("provider", "media_type", "external_id"),
        UniqueConstraint("title_id", "provider"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    provider: Mapped[str] = mapped_column(String(20))
    media_type: Mapped[str] = mapped_column(String(8))
    external_id: Mapped[str] = mapped_column(String(60))


class TitleVideo(Base):
    __tablename__ = "title_videos"
    __table_args__ = (UniqueConstraint("title_id", "site", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    site: Mapped[str] = mapped_column(String(30))
    key: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(300), default="")
    video_type: Mapped[str] = mapped_column(String(40), default="")
    official: Mapped[bool] = mapped_column(default=False)


class TitleRelation(Base):
    __tablename__ = "title_relations"

    title_id: Mapped[int] = title_fk(primary_key=True)
    related_title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), primary_key=True
    )
    relation: Mapped[str] = mapped_column(String(20), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer, default=0)


class TitleListEntry(Base):
    """Membership of a provider list such as "trending movies"."""

    __tablename__ = "title_list_entries"

    list_key: Mapped[str] = mapped_column(String(60), primary_key=True)
    title_id: Mapped[int] = title_fk(primary_key=True)
    rank: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(20))
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TitleStreaming(Base):
    __tablename__ = "title_streaming"
    __table_args__ = (
        UniqueConstraint("title_id", "country", "provider_name", "availability_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    country: Mapped[str] = mapped_column(String(2), index=True)
    provider_name: Mapped[str] = mapped_column(String(120), index=True)
    availability_type: Mapped[str] = mapped_column(String(20))
    logo_url: Mapped[str | None] = mapped_column(String(600))
    link: Mapped[str | None] = mapped_column(String(600))
    source: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
