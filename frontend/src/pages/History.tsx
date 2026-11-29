import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/common/Button";
import { Chip, EmptyState, ErrorState, PageHeader, Pagination, Select, Skeleton } from "@/components/common";
import { Poster } from "@/components/movies/Poster";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { HistoryEntry } from "@/types/api";
import { count, date, href, STATUS_LABELS, subtitle } from "@/utils/format";

function Entry({ item }: { item: HistoryEntry }) {
  const { state, progress } = item;
  return (
    <li className="flex gap-4 rounded-2xl border border-line bg-surface p-4">
      <Link to={href(item)} className="w-16 shrink-0 sm:w-20" tabIndex={-1} aria-hidden>
        <Poster src={item.poster_url} title={item.title} year={item.year} className="[&_span]:hidden" />
      </Link>
      <div className="min-w-0 flex-1">
        <h2 className="text-base font-semibold">
          <Link to={href(item)} className="hover:text-accent">
            {item.title}
          </Link>
        </h2>
        <p className="text-xs text-faint">{item.media_type === "tv" ? "TV series" : "Movie"} &middot; {subtitle(item)}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {state.status && <Chip tone="accent">{STATUS_LABELS[state.status]}</Chip>}
          {state.watchlist && <Chip>Want to watch</Chip>}
          {state.rating !== null && <Chip>Rated {state.rating}/5</Chip>}
          {state.favorite && <Chip>Favourite</Chip>}
          {state.watch_count > 1 && <Chip>Watched {state.watch_count} times</Chip>}
        </div>
        <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted">
          <div className="flex gap-1.5">
            <dt className="text-faint">Added</dt>
            <dd>{date(item.date_added)}</dd>
          </div>
          {item.viewings.length > 0 && (
            <div className="flex gap-1.5">
              <dt className="text-faint">Watched</dt>
              <dd>{item.viewings.map((v) => date(v.watched_on)).join(", ")}</dd>
            </div>
          )}
        </dl>
        {progress && (
          <div className="mt-3 max-w-md">
            <p className="mb-1 text-xs text-muted">
              {progress.watched_episodes}/{progress.total_episodes} episodes
              {Object.keys(progress.seasons_watched).length > 0 && ` across ${count(Object.keys(progress.seasons_watched).length, "season")}`}
              {progress.last_watched && ` · last S${progress.last_watched.season_number} E${progress.last_watched.episode_number}`}
            </p>
            <div className="h-1.5 overflow-hidden rounded-full bg-surface-3" role="progressbar" aria-label={`${item.title} progress`} aria-valuenow={progress.percent} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-full bg-accent" style={{ width: `${progress.percent}%` }} />
            </div>
          </div>
        )}
        {item.review && <p className="mt-2 line-clamp-2 border-l-2 border-line-strong pl-3 text-sm text-muted">{item.review}</p>}
      </div>
    </li>
  );
}

export default function History() {
  useDocumentTitle("History");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: ["history", type, page],
    queryFn: () => api.get<{ items: HistoryEntry[]; total: number; page: number; pages: number }>("/history", { media_type: type, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  return (
    <div>
      <PageHeader
        title="History"
        description="Your viewing record, ratings and progress, most recent first."
        actions={
          <Select
            aria-label="Type"
            className="w-36"
            value={type}
            placeholder="All types"
            options={[{ value: "movie", label: "Movies" }, { value: "tv", label: "TV series" }]}
            onChange={(e) => {
              setType(e.target.value);
              setPage(1);
            }}
          />
        }
      />
      {query.isPending ? (
        <div className="space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-32 w-full rounded-2xl" />)}</div>
      ) : query.isError ? (
        <ErrorState error={query.error} retry={() => query.refetch()} />
      ) : query.data.items.length ? (
        <>
          <p className="mb-3 text-sm text-faint">{count(query.data.total, "title")} tracked</p>
          <ul className="space-y-3">
            {query.data.items.map((item) => <Entry key={item.id} item={item} />)}
          </ul>
          <Pagination page={query.data.page} pages={query.data.pages} onChange={setPage} />
        </>
      ) : (
        <EmptyState title="No history yet" description="Rate something, mark it watched or add it to your watchlist." action={<Button asChild variant="primary"><Link to="/discover">Discover titles</Link></Button>} />
      )}
    </div>
  );
}
