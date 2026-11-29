"""Everything a user does with a title. Each signal has exactly one current row."""

from __future__ import annotations

from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.database.base import utcnow
from app.models import activity as a
from app.models.metadata import Episode, Title
from app.services import profile_state

FINISHED = ("watched", "completed")


class InteractionService:
    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id

    def title(self, title_id: int) -> Title:
        title = self.db.get(Title, title_id)
        if title is None:
            raise NotFoundError("Title not found.")
        return title

    def _one(self, model, title_id: int, **extra):
        return self.db.scalar(
            select(model).filter_by(user_id=self.user_id, title_id=title_id, **extra)
        )

    def _changed(self) -> None:
        self.db.flush()
        profile_state.touch(self.db, self.user_id)

    # -- ratings & feedback ------------------------------------------------------

    def set_rating(self, title_id: int, rating: float | None) -> None:
        self.title(title_id)
        row = self._one(a.UserRating, title_id)
        if rating is None:
            if row:
                self.db.delete(row)
                self._changed()
            return
        if not 0.5 <= rating <= 5 or (rating * 2) != int(rating * 2):
            raise ValidationFailed("Ratings go from 0.5 to 5 stars in half-star steps.")
        if row is None:
            self.db.add(a.UserRating(user_id=self.user_id, title_id=title_id, rating=rating))
        elif row.rating == rating:
            return  # repeating the same rating is not a new signal
        else:
            row.rating = rating
        if rating >= 3.5:
            self._clear_feedback(title_id, "interest")
        self._changed()

    def set_feedback(
        self, title_id: int, feedback_type: str, explanation: str = "", source: str = "",
        focus: list[str] | None = None,
    ) -> None:
        title = self.title(title_id)
        if feedback_type == "already_watched":
            self.set_status(
                title_id, "watched" if title.media_type == "movie" else "completed",
                record_event=False,
            )
            return
        category = next(
            (c for c, kinds in a.FEEDBACK_CATEGORIES.items() if feedback_type in kinds), None
        )
        if category is None:
            raise ValidationFailed("Unknown feedback type.")
        row = self._one(a.RecommendationFeedback, title_id, category=category)
        explanation = explanation.strip()[:1000]
        focus = list(dict.fromkeys(f[:120] for f in focus or []))[:10]
        if (row and row.feedback_type == feedback_type and row.explanation == explanation
                and row.focus == focus):
            return
        if row is None:
            row = a.RecommendationFeedback(
                user_id=self.user_id, title_id=title_id, category=category
            )
            self.db.add(row)
        row.feedback_type, row.explanation, row.source = feedback_type, explanation, source[:40]
        row.focus = focus
        # Contradictory states cannot coexist.
        if feedback_type in ("loved", "liked", "more_like_this"):
            self._clear_feedback(title_id, "interest")
        if feedback_type in ("not_interested", "hidden", "disliked"):
            self.set_watchlist(title_id, False)
        if feedback_type == "disliked":
            self.set_favorite(title_id, False)
        self._changed()

    def _clear_feedback(self, title_id: int, category: str) -> bool:
        result = self.db.execute(
            delete(a.RecommendationFeedback).where(
                a.RecommendationFeedback.user_id == self.user_id,
                a.RecommendationFeedback.title_id == title_id,
                a.RecommendationFeedback.category == category,
            )
        )
        return bool(result.rowcount)

    def clear_feedback(self, title_id: int, category: str) -> None:
        if category not in a.FEEDBACK_CATEGORIES:
            raise ValidationFailed("Unknown feedback category.")
        if self._clear_feedback(title_id, category):
            self._changed()

    # -- favorites, watchlist, status -------------------------------------------

    def set_favorite(self, title_id: int, value: bool) -> None:
        self.title(title_id)
        row = self._one(a.UserFavorite, title_id)
        if value and row is None:
            self.db.add(a.UserFavorite(user_id=self.user_id, title_id=title_id))
            self._clear_feedback(title_id, "interest")
            self._changed()
        elif not value and row is not None:
            self.db.delete(row)
            self._changed()

    def set_watchlist(self, title_id: int, value: bool, priority: int = 0) -> None:
        self.title(title_id)
        row = self._one(a.UserWatchlistItem, title_id)
        if value:
            if row is None:
                self.db.add(
                    a.UserWatchlistItem(
                        user_id=self.user_id, title_id=title_id, priority=priority
                    )
                )
                self._clear_feedback(title_id, "interest")
                self._changed()
            else:
                row.priority = priority
        elif row is not None:
            self.db.delete(row)
            self._changed()

    def set_status(
        self, title_id: int, status: str | None, *,
        watched_on: date | None = None, record_event: bool = True,
    ) -> None:
        self.title(title_id)
        row = self._one(a.UserTitleStatus, title_id)
        if status is None:
            if row:
                self.db.delete(row)
                self._changed()
            return
        if status not in a.VIEWING_STATUSES:
            raise ValidationFailed("Unknown viewing status.")
        changed = row is None or row.status != status
        if row is None:
            row = a.UserTitleStatus(user_id=self.user_id, title_id=title_id, status=status)
            self.db.add(row)
        row.status = status
        if status in ("watching", "rewatching") and row.started_at is None:
            row.started_at = utcnow()
        if status in FINISHED:
            row.finished_at = row.finished_at if not changed else utcnow()
            self.set_watchlist(title_id, False)
            has_history = self.db.scalar(
                select(a.UserWatchEvent.id).filter_by(user_id=self.user_id, title_id=title_id)
            )
            if record_event and (watched_on or (changed and not has_history)):
                self._add_event(title_id, watched_on or date.today())
        if status in ("watching", "rewatching", "dropped", "on_hold"):
            self.set_watchlist(title_id, False)
        if changed:
            self._changed()

    # -- history ------------------------------------------------------------------

    def _add_event(self, title_id: int, watched_on: date) -> bool:
        if watched_on > date.today():
            raise ValidationFailed("A viewing date cannot be in the future.")
        if self._one(a.UserWatchEvent, title_id, watched_on=watched_on):
            return False
        self.db.add(
            a.UserWatchEvent(user_id=self.user_id, title_id=title_id, watched_on=watched_on)
        )
        self.db.flush()
        return True

    def log_viewing(self, title_id: int, watched_on: date) -> None:
        """Record a viewing; a second distinct date counts as a rewatch."""
        title = self.title(title_id)
        added = self._add_event(title_id, watched_on)
        if not self._one(a.UserTitleStatus, title_id):
            self.set_status(
                title_id, "watched" if title.media_type == "movie" else "completed",
                record_event=False,
            )
        self.set_watchlist(title_id, False)
        if added:
            self._changed()

    def delete_viewing(self, event_id: int) -> None:
        row = self.db.get(a.UserWatchEvent, event_id)
        if row is None or row.user_id != self.user_id:
            raise NotFoundError("History entry not found.")
        self.db.delete(row)
        self._changed()

    # -- episodes -----------------------------------------------------------------

    def set_episodes(self, title_id: int, episode_ids: list[int], watched: bool) -> None:
        title = self.title(title_id)
        if title.media_type != "tv":
            raise ValidationFailed("Episode progress applies to TV series only.")
        valid = set(
            self.db.scalars(
                select(Episode.id).where(
                    Episode.title_id == title_id, Episode.id.in_(episode_ids)
                )
            )
        )
        if len(valid) != len(set(episode_ids)):
            raise NotFoundError("Episode not found for this series.")
        existing = {
            r.episode_id: r
            for r in self.db.scalars(
                select(a.UserEpisodeProgress).where(
                    a.UserEpisodeProgress.user_id == self.user_id,
                    a.UserEpisodeProgress.title_id == title_id,
                )
            )
        }
        changed = False
        for episode_id in valid:
            if watched and episode_id not in existing:
                self.db.add(
                    a.UserEpisodeProgress(
                        user_id=self.user_id, title_id=title_id, episode_id=episode_id
                    )
                )
                changed = True
            elif not watched and episode_id in existing:
                self.db.delete(existing[episode_id])
                changed = True
        if changed:
            self.db.flush()
            self._sync_series_status(title)
            self._changed()

    def _sync_series_status(self, title: Title) -> None:
        progress = self.progress(title.id)
        current = self._one(a.UserTitleStatus, title.id)
        if progress["watched_episodes"] == 0:
            if current and current.status == "watching":
                self.set_status(title.id, None)
            return
        finished = (
            progress["aired_episodes"] > 0
            and progress["watched_aired_episodes"] >= progress["aired_episodes"]
            and progress["all_seasons_loaded"]
            and (title.status or "").lower() in ("ended", "canceled", "cancelled")
        )
        if finished:
            self.set_status(title.id, "completed")
        elif current is None or current.status in ("completed", "watched", "dropped", "on_hold"):
            if current and current.status == "completed" and progress["next_episode"] is None:
                return
            self.set_status(title.id, "watching")
        self.set_watchlist(title.id, False)

    def progress(self, title_id: int) -> dict:
        title = self.title(title_id)
        episodes = self.db.scalars(
            select(Episode)
            .where(Episode.title_id == title_id, Episode.season_number > 0)
            .order_by(Episode.season_number, Episode.episode_number)
        ).all()
        rows = self.db.scalars(
            select(a.UserEpisodeProgress)
            .where(a.UserEpisodeProgress.user_id == self.user_id,
                   a.UserEpisodeProgress.title_id == title_id)
            .order_by(a.UserEpisodeProgress.watched_at, a.UserEpisodeProgress.id)
        ).all()
        watched_ids = {r.episode_id for r in rows}
        today = date.today()
        aired = [e for e in episodes if e.air_date is None or e.air_date <= today]
        by_id = {e.id: e for e in episodes}
        watched = [by_id[i] for i in watched_ids if i in by_id]
        last = max(watched, key=lambda e: (e.season_number, e.episode_number), default=None)
        upcoming = next((e for e in aired if e.id not in watched_ids
                         and (last is None or (e.season_number, e.episode_number)
                              > (last.season_number, last.episode_number))), None)
        seasons: dict[int, int] = {}
        for episode in watched:
            seasons[episode.season_number] = seasons.get(episode.season_number, 0) + 1
        regular = [s for s in title.seasons if s.season_number > 0]
        total = title.tv_show.number_of_episodes if title.tv_show else None
        total = max(total or 0, len(episodes))
        loaded = bool(regular) and all(
            s.episodes_fetched_at is not None or (s.episode_count or 0) == 0 for s in regular
        )

        def brief(episode):
            return None if episode is None else {
                "id": episode.id, "season_number": episode.season_number,
                "episode_number": episode.episode_number, "name": episode.name,
            }

        return {
            "watched_episode_ids": sorted(watched_ids),
            "watched_episodes": len(watched),
            "watched_aired_episodes": sum(e.id in watched_ids for e in aired),
            "aired_episodes": len(aired),
            "total_episodes": total,
            "percent": round(100 * len(watched) / total) if total else 0,
            "seasons_watched": seasons,
            "all_seasons_loaded": loaded,
            "last_watched": brief(last),
            "next_episode": brief(upcoming),
        }

    # -- notes & reviews ----------------------------------------------------------

    def set_note(self, title_id: int, body: str) -> None:
        self.title(title_id)
        row = self._one(a.UserNote, title_id)
        body = body.strip()
        if not body:
            if row:
                self.db.delete(row)
        elif row:
            row.body = body
        else:
            self.db.add(a.UserNote(user_id=self.user_id, title_id=title_id, body=body))
        self.db.flush()

    def set_review(self, title_id: int, body: str, is_public: bool, spoilers: bool):
        self.title(title_id)
        body = body.strip()
        if len(body) < 3:
            raise ValidationFailed("Write at least a few words.")
        row = self._one(a.UserReview, title_id)
        changed = row is None or row.body != body
        if row is None:
            row = a.UserReview(user_id=self.user_id, title_id=title_id, body=body)
            self.db.add(row)
        row.body, row.is_public, row.contains_spoilers = body, is_public, spoilers
        if changed:
            self._changed()
        else:
            self.db.flush()
        return row

    def delete_review(self, title_id: int) -> None:
        row = self._one(a.UserReview, title_id)
        if row:
            self.db.delete(row)
            self._changed()

    # -- state ------------------------------------------------------------------------

    def states(self, title_ids: list[int]) -> dict[int, dict]:
        """Compact interaction state for many titles at once (cards and details)."""
        states = {
            i: {"rating": None, "reaction": None, "interest": None, "steer": None,
                "favorite": False, "watchlist": False, "status": None, "watch_count": 0}
            for i in title_ids
        }
        if not title_ids:
            return states

        def mine(model):
            return self.db.scalars(
                select(model).where(model.user_id == self.user_id, model.title_id.in_(title_ids))
            )

        for row in mine(a.UserRating):
            states[row.title_id]["rating"] = row.rating
        for row in mine(a.RecommendationFeedback):
            states[row.title_id][row.category] = row.feedback_type
        for row in mine(a.UserFavorite):
            states[row.title_id]["favorite"] = True
        for row in mine(a.UserWatchlistItem):
            states[row.title_id]["watchlist"] = True
        for row in mine(a.UserTitleStatus):
            states[row.title_id]["status"] = row.status
        counts = self.db.execute(
            select(a.UserWatchEvent.title_id, func.count())
            .where(a.UserWatchEvent.user_id == self.user_id,
                   a.UserWatchEvent.title_id.in_(title_ids))
            .group_by(a.UserWatchEvent.title_id)
        )
        for title_id, count in counts:
            states[title_id]["watch_count"] = count
        return states

    def state(self, title_id: int) -> dict:
        state = self.states([title_id])[title_id]
        note = self._one(a.UserNote, title_id)
        review = self._one(a.UserReview, title_id)
        events = self.db.scalars(
            select(a.UserWatchEvent)
            .filter_by(user_id=self.user_id, title_id=title_id)
            .order_by(a.UserWatchEvent.watched_on.desc())
        ).all()
        explanations = {
            r.category: r.explanation
            for r in self.db.scalars(
                select(a.RecommendationFeedback).filter_by(
                    user_id=self.user_id, title_id=title_id
                )
            )
            if r.explanation
        }
        lists = self.db.scalars(
            select(a.UserCustomListItem.list_id)
            .join(a.UserCustomList, a.UserCustomList.id == a.UserCustomListItem.list_id)
            .where(a.UserCustomList.user_id == self.user_id,
                   a.UserCustomListItem.title_id == title_id)
        ).all()
        return state | {
            "note": note.body if note else "",
            "review": None if review is None else {
                "body": review.body, "is_public": review.is_public,
                "contains_spoilers": review.contains_spoilers,
                "updated_at": review.updated_at,
            },
            "viewings": [{"id": e.id, "watched_on": e.watched_on} for e in events],
            "feedback_explanations": explanations,
            "list_ids": list(lists),
        }

    # -- custom lists ------------------------------------------------------------

    def get_list(self, list_id: int) -> a.UserCustomList:
        row = self.db.get(a.UserCustomList, list_id)
        if row is None or row.user_id != self.user_id:
            raise NotFoundError("List not found.")
        return row

    def save_list(self, name: str, description: str, list_id: int | None = None):
        name = name.strip()
        if not name:
            raise ValidationFailed("Give the list a name.")
        clash = self.db.scalar(
            select(a.UserCustomList.id).where(
                a.UserCustomList.user_id == self.user_id,
                func.lower(a.UserCustomList.name) == name.lower(),
                a.UserCustomList.id != (list_id or 0),
            )
        )
        if clash:
            raise ConflictError("You already have a list with that name.")
        row = self.get_list(list_id) if list_id else a.UserCustomList(user_id=self.user_id)
        row.name, row.description = name, description.strip()
        self.db.add(row)
        self.db.flush()
        return row

    def delete_list(self, list_id: int) -> None:
        self.db.delete(self.get_list(list_id))

    def set_list_item(self, list_id: int, title_id: int, present: bool) -> None:
        row = self.get_list(list_id)
        self.title(title_id)
        existing = next((i for i in row.items if i.title_id == title_id), None)
        if present and existing is None:
            position = max((i.position for i in row.items), default=-1) + 1
            row.items.append(a.UserCustomListItem(title_id=title_id, position=position))
        elif not present and existing is not None:
            row.items.remove(existing)
        else:
            return
        row.updated_at = utcnow()
        self.db.flush()
