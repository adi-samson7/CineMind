"""Read models for a user's personal library: watchlist, history and custom lists."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import activity as a
from app.models.metadata import Title
from app.services import title_presenter
from app.services.interaction_service import InteractionService
from app.services.recommendation_service import RecommendationService

WATCHLIST_TABS = (
    "want_to_watch", "watching", "watched", "completed", "on_hold", "dropped", "rewatch",
    "favorites",
)


class LibraryService:
    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id
        self.recommendations = RecommendationService(db, user_id)

    def _of_type(self, ids: list[int], media_type: str | None) -> list[int]:
        if not media_type or not ids:
            return ids
        keep = set(
            self.db.scalars(
                select(Title.id).where(Title.id.in_(ids), Title.media_type == media_type)
            )
        )
        return [i for i in ids if i in keep]

    # -- watchlist ---------------------------------------------------------------

    def _tab_ids(self, tab: str) -> list[int]:
        uid = self.user_id
        if tab == "want_to_watch":
            item = a.UserWatchlistItem
            statement = (
                select(item.title_id).where(item.user_id == uid)
                .order_by(item.priority.desc(), item.added_at.desc())
            )
        elif tab == "favorites":
            statement = (
                select(a.UserFavorite.title_id).where(a.UserFavorite.user_id == uid)
                .order_by(a.UserFavorite.created_at.desc())
            )
        else:
            status = "rewatching" if tab == "rewatch" else tab
            statement = (
                select(a.UserTitleStatus.title_id)
                .where(a.UserTitleStatus.user_id == uid, a.UserTitleStatus.status == status)
                .order_by(a.UserTitleStatus.updated_at.desc())
            )
        ids = list(self.db.scalars(statement))
        if tab == "rewatch":  # marked "rewatching", plus anything seen more than once
            repeated = self.db.scalars(
                select(a.UserWatchEvent.title_id)
                .where(a.UserWatchEvent.user_id == uid)
                .group_by(a.UserWatchEvent.title_id)
                .having(func.count() > 1)
                .order_by(func.count().desc())
            )
            ids = list(dict.fromkeys(ids + list(repeated)))
        return ids

    def watchlist(self, tab: str, media_type: str | None = None) -> dict:
        if tab not in WATCHLIST_TABS:
            tab = WATCHLIST_TABS[0]
        by_tab = {name: self._of_type(self._tab_ids(name), media_type) for name in WATCHLIST_TABS}
        return {
            "tab": tab,
            "counts": {name: len(ids) for name, ids in by_tab.items()},
            "items": self.recommendations.annotate(by_tab[tab]),
        }

    # -- history -----------------------------------------------------------------

    def history(self, media_type: str | None, page: int, page_size: int) -> dict:
        """Every title the user has tracked, with dates, rating, review and progress."""
        uid = self.user_id
        last_activity: dict[int, datetime] = {}
        added: dict[int, datetime] = {}
        for model, stamp in (
            (a.UserWatchlistItem, "added_at"), (a.UserTitleStatus, "updated_at"),
            (a.UserWatchEvent, "created_at"), (a.UserRating, "updated_at"),
            (a.UserEpisodeProgress, "watched_at"),
        ):
            for row in self.db.scalars(select(model).where(model.user_id == uid)):
                when = getattr(row, stamp)
                if row.title_id not in last_activity or when > last_activity[row.title_id]:
                    last_activity[row.title_id] = when
                first = getattr(row, "created_at", None) or when
                if row.title_id not in added or first < added[row.title_id]:
                    added[row.title_id] = first
        ids = sorted(last_activity, key=lambda i: last_activity[i], reverse=True)
        ids = self._of_type(ids, media_type)
        window = ids[(page - 1) * page_size : page * page_size]

        interactions = InteractionService(self.db, uid)
        reviews = dict(
            self.db.execute(
                select(a.UserReview.title_id, a.UserReview.body)
                .where(a.UserReview.user_id == uid)
            ).all()
        )
        events: dict[int, list[dict]] = {}
        for event in self.db.scalars(
            select(a.UserWatchEvent)
            .where(a.UserWatchEvent.user_id == uid, a.UserWatchEvent.title_id.in_(window))
            .order_by(a.UserWatchEvent.watched_on.desc())
        ):
            events.setdefault(event.title_id, []).append(
                {"id": event.id, "watched_on": event.watched_on}
            )
        items = []
        for card in self.recommendations.annotate(window):
            title_id = card["id"]
            entry = card | {
                "date_added": added[title_id], "last_activity": last_activity[title_id],
                "viewings": events.get(title_id, []), "review": reviews.get(title_id),
                "progress": None,
            }
            if card["media_type"] == "tv":
                progress = interactions.progress(title_id)
                if progress["watched_episodes"]:
                    progress.pop("watched_episode_ids")
                    entry["progress"] = progress
            items.append(entry)
        return {"items": items, "total": len(ids), "page": page,
                "pages": max(1, -(-len(ids) // page_size))}

    # -- custom lists ------------------------------------------------------------

    def list_data(self, row: a.UserCustomList, *, with_items: bool) -> dict:
        ids = [i.title_id for i in row.items]
        titles = title_presenter.load_titles(self.db, ids[:4])
        data = {
            "id": row.id, "name": row.name, "description": row.description,
            "count": len(ids), "updated_at": row.updated_at,
            "posters": [
                title_presenter.thumbnail(titles[i].display_poster_url) for i in ids[:4] if i in titles
            ],
        }
        if with_items:
            data["items"] = self.recommendations.annotate(ids)
        return data

    def lists(self) -> list[dict]:
        rows = self.db.scalars(
            select(a.UserCustomList).where(a.UserCustomList.user_id == self.user_id)
            .order_by(a.UserCustomList.name)
        ).all()
        return [self.list_data(row, with_items=False) for row in rows]

    def rated(self) -> list[dict]:
        rows = self.db.scalars(
            select(a.UserRating).where(a.UserRating.user_id == self.user_id)
            .order_by(a.UserRating.updated_at.desc())
        ).all()
        return self.recommendations.annotate(
            [r.title_id for r in rows], {r.title_id: {"rated_at": r.updated_at} for r in rows}
        )
