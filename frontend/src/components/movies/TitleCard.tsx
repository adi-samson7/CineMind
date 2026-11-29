import { Bookmark, BookmarkCheck, Heart, MoreHorizontal, Sparkles, Star } from "lucide-react";
import { Link } from "react-router";
import { MatchBadge } from "@/components/recommendations/MatchBadge";
import { FeedbackMenu } from "@/components/recommendations/FeedbackMenu";
import { useTitleActions } from "@/hooks/useTitleActions";
import type { TitleCard as Card } from "@/types/api";
import { cn, href, STATUS_LABELS, subtitle } from "@/utils/format";
import { Poster } from "./Poster";

const overlayButton =
  "flex size-7 items-center justify-center rounded-full md:size-8 border border-white/15 bg-black/75 text-white " +
  "transition hover:bg-black hover:scale-105";

export function TitleCard({ item, showReason }: { item: Card; showReason?: boolean }) {
  const actions = useTitleActions(item.id);
  const { state } = item;
  const reason = item.explanations[0]?.text;
  const dismissed = state.interest !== null || state.reaction === "disliked";
  const hoverText = reason ?? item.overview;

  return (
    <article className={cn("group relative min-w-0", dismissed && "opacity-45")}>
      <div className="relative transition-transform duration-200 group-hover:-translate-y-1">
        <Link to={href(item)} tabIndex={-1} aria-hidden className="block">
          <Poster src={item.poster_url} title={item.title} year={item.year} kind={item.media_type === "tv" ? "TV" : "Movie"} />
          {hoverText && (
            <span className="pointer-events-none absolute inset-x-0 bottom-0 hidden rounded-b-xl bg-black/88 p-3 text-xs leading-relaxed text-white/90 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 md:block">
              <span className="line-clamp-6">{hoverText}</span>
              {item.genres.length > 0 && (
                <span className="mt-1.5 block text-[11px] text-white/55">
                  {item.genres.slice(0, 3).join(", ")}
                </span>
              )}
            </span>
          )}
        </Link>
        {item.poster_url && (
          <span className="pointer-events-none absolute bottom-2 left-2 rounded bg-black/75 px-1.5 py-0.5 text-[10px] font-semibold text-white/85 md:group-focus-within:opacity-0 md:group-hover:opacity-0">
            {item.media_type === "tv" ? "TV" : "Movie"}
          </span>
        )}
        <div className="absolute left-2 top-2 flex flex-col items-start gap-1">
          <MatchBadge match={item.match} />
          {item.is_exploration && (
            <span
              title="An exploration pick, outside your usual taste"
              className="inline-flex items-center gap-1 rounded-md bg-series-3 px-1.5 py-0.5 text-[11px] font-semibold text-black"
            >
              <Sparkles className="size-3" aria-hidden /> Explore
            </span>
          )}
        </div>
        <div className="absolute bottom-2 right-2 flex gap-1.5 md:bottom-auto md:top-2 md:flex-col md:opacity-0 md:transition-opacity md:group-focus-within:opacity-100 md:group-hover:opacity-100">
          <button
            type="button"
            className={cn(overlayButton, state.favorite && "!text-bad")}
            aria-label={state.favorite ? `Remove ${item.title} from favourites` : `Add ${item.title} to favourites`}
            aria-pressed={state.favorite}
            onClick={() => actions.favorite.mutate(!state.favorite)}
          >
            <Heart className={cn("size-4", state.favorite && "fill-current")} />
          </button>
          <button
            type="button"
            className={cn(overlayButton, state.watchlist && "!text-accent")}
            aria-label={state.watchlist ? `Remove ${item.title} from watchlist` : `Add ${item.title} to watchlist`}
            aria-pressed={state.watchlist}
            onClick={() => actions.watchlist.mutate(!state.watchlist)}
          >
            {state.watchlist ? <BookmarkCheck className="size-4" /> : <Bookmark className="size-4" />}
          </button>
          <FeedbackMenu
            id={item.id}
            title={item.title}
            mediaType={item.media_type}
            state={state}
            trigger={
              <button type="button" className={overlayButton} aria-label={`Feedback for ${item.title}`}>
                <MoreHorizontal className="size-4" />
              </button>
            }
          />
        </div>
      </div>

      <div className="mt-2.5">
        <h3 className="truncate text-sm font-medium" title={item.title}>
          <Link to={href(item)} className="hover:text-accent">
            {item.title}
          </Link>
        </h3>
        <div className="mt-0.5 flex items-center justify-between gap-2 text-xs text-faint">
          <span className="truncate">{subtitle(item)}</span>
          {item.vote_average !== null && (
            <span
              className="flex shrink-0 items-center gap-1 text-muted"
              title={`Rating from ${item.rating_source?.toUpperCase() ?? "provider"} (out of 10)`}
            >
              <Star className="size-3 fill-accent text-accent" aria-hidden />
              {item.vote_average.toFixed(1)}
            </span>
          )}
        </div>
        {(state.status || state.rating !== null) && (
          <p className="mt-0.5 truncate text-[11px] text-accent/90">
            {[state.status && STATUS_LABELS[state.status], state.rating !== null && `You: ${state.rating}/5`]
              .filter(Boolean)
              .join(" · ")}
          </p>
        )}
        {dismissed && <p className="mt-0.5 text-[11px] text-faint">Will not be recommended again</p>}
        {showReason && reason && !dismissed && (
          <p className="mt-1 line-clamp-2 text-xs leading-snug text-muted">{reason}</p>
        )}
        {item.matched && item.matched.length > 0 && (
          <p className="mt-1 line-clamp-3 text-xs leading-snug text-muted">{item.matched.join(" · ")}</p>
        )}
        {item.roles && (
          <p className="mt-1 truncate text-xs text-muted">{item.roles.join(", ")}</p>
        )}
      </div>
    </article>
  );
}
