import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronDown } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/common/Button";
import { ErrorState, Skeleton } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { applyState } from "@/hooks/useTitleActions";
import { api } from "@/services/api";
import type { FullTitleState, Progress, Season, SeasonSummary } from "@/types/api";
import { cn, count, date, runtime } from "@/utils/format";

interface ProgressResult {
  progress: Progress;
  state: FullTitleState;
}

function useEpisodeActions(titleId: number) {
  const client = useQueryClient();
  const toast = useToast();
  const done = (result: ProgressResult) => {
    applyState(client, titleId, result.state);
    client.invalidateQueries({ queryKey: ["season", titleId] });
    client.invalidateQueries({ queryKey: ["title", titleId] });
  };
  const onError = (error: Error) => toast.error(error.message);
  return {
    episodes: useMutation({
      mutationFn: (body: { episode_ids: number[]; watched: boolean }) =>
        api.put<ProgressResult>(`/tv/${titleId}/episodes`, body),
      onSuccess: done,
      onError,
    }),
    season: useMutation({
      mutationFn: ({ number, value }: { number: number; value: boolean }) =>
        api.put<ProgressResult>(`/tv/${titleId}/seasons/${number}/watched`, { value }),
      onSuccess: done,
      onError,
    }),
  };
}

function Episodes({ titleId, number }: { titleId: number; number: number }) {
  const actions = useEpisodeActions(titleId);
  const query = useQuery({
    queryKey: ["season", titleId, number],
    queryFn: () => api.get<Season>(`/tv/${titleId}/seasons/${number}`),
  });
  if (query.isPending) return <Skeleton className="m-4 h-20" />;
  if (query.isError) return <div className="p-4"><ErrorState error={query.error} retry={() => query.refetch()} /></div>;
  if (!query.data.episodes.length) return <p className="p-4 text-sm text-faint">No episode information is available.</p>;
  return (
    <ol className="divide-y divide-line">
      {query.data.episodes.map((e) => (
        <li key={e.id} className="flex items-start gap-3 px-4 py-3">
          <button
            type="button"
            role="checkbox"
            aria-checked={e.watched}
            aria-label={`Episode ${e.episode_number} ${e.name}: watched`}
            disabled={actions.episodes.isPending}
            onClick={() => actions.episodes.mutate({ episode_ids: [e.id], watched: !e.watched })}
            className={cn(
              "mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-md border",
              e.watched ? "border-accent bg-accent text-accent-ink" : "border-line-strong hover:border-accent",
            )}
          >
            {e.watched && <Check className="size-4" />}
          </button>
          {e.still_url && (
            <img src={e.still_url} alt="" loading="lazy" referrerPolicy="no-referrer" className="hidden h-16 w-28 shrink-0 rounded-md object-cover sm:block" />
          )}
          <div className="min-w-0">
            <p className="text-sm font-medium">
              {e.episode_number}. {e.name || "Untitled"}
            </p>
            <p className="text-xs text-faint">
              {[e.air_date ? date(e.air_date) : null, runtime(e.runtime_minutes), e.vote_average ? `${e.vote_average.toFixed(1)}/10` : null]
                .filter(Boolean)
                .join(" · ")}
            </p>
            {e.overview && <p className="mt-1 line-clamp-2 text-xs text-muted">{e.overview}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}

export function SeasonList({ titleId, seasons, progress }: { titleId: number; seasons: SeasonSummary[]; progress?: Progress }) {
  const [open, setOpen] = useState<number | null>(null);
  const actions = useEpisodeActions(titleId);
  const ordered = [...seasons].sort((a, b) => (a.season_number || 999) - (b.season_number || 999));
  if (!ordered.length) return <p className="text-sm text-faint">Season information is not available for this series.</p>;
  return (
    <div>
      {progress && progress.watched_episodes > 0 && (
        <div className="mb-4">
          <div className="mb-1.5 flex justify-between text-sm text-muted">
            <span>
              {progress.watched_episodes} of {progress.total_episodes} episodes watched
            </span>
            <span>{progress.percent}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-surface-3" role="progressbar" aria-label="Series progress" aria-valuenow={progress.percent} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full bg-accent" style={{ width: `${progress.percent}%` }} />
          </div>
          <p className="mt-1.5 text-xs text-faint">
            {progress.last_watched && `Last watched: S${progress.last_watched.season_number} E${progress.last_watched.episode_number}. `}
            {progress.next_episode && `Up next: S${progress.next_episode.season_number} E${progress.next_episode.episode_number}.`}
          </p>
        </div>
      )}
      <ul className="space-y-2">
        {ordered.map((s) => {
          const expanded = open === s.season_number;
          const watched = progress?.seasons_watched[String(s.season_number)] ?? 0;
          const complete = !!s.episode_count && watched >= s.episode_count;
          return (
            <li key={s.season_number} className="overflow-hidden rounded-2xl border border-line bg-surface">
              <div className="flex items-center gap-3 px-4 py-3">
                <button type="button" className="flex min-w-0 flex-1 items-center gap-3 text-left" aria-expanded={expanded} onClick={() => setOpen(expanded ? null : s.season_number)}>
                  <ChevronDown className={cn("size-4 shrink-0 transition-transform", expanded && "rotate-180")} aria-hidden />
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{s.name || `Season ${s.season_number}`}</span>
                    <span className="block text-xs text-faint">
                      {[s.air_date?.slice(0, 4), s.episode_count ? count(s.episode_count, "episode") : null, watched ? `${watched} watched` : null]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </span>
                </button>
                {s.season_number > 0 && (
                  <Button size="sm" variant={complete ? "ghost" : "secondary"} loading={actions.season.isPending && actions.season.variables?.number === s.season_number} onClick={() => actions.season.mutate({ number: s.season_number, value: !complete })}>
                    {complete ? "Unmark season" : "Mark season watched"}
                  </Button>
                )}
              </div>
              <AnimatePresence initial={false}>
                {expanded && (
                  <motion.div initial={{ height: 0 }} animate={{ height: "auto" }} exit={{ height: 0 }} className="overflow-hidden border-t border-line">
                    {s.overview && <p className="px-4 pt-3 text-sm text-muted">{s.overview}</p>}
                    <Episodes titleId={titleId} number={s.season_number} />
                  </motion.div>
                )}
              </AnimatePresence>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
