import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { useSearchParams } from "react-router";
import { Button } from "@/components/common/Button";
import { Card, Chip, ErrorState, PageHeader, Skeleton, Tabs } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { ColumnChart, StatTile } from "@/components/charts";
import { useAuth } from "@/hooks/useAuth";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { Performance, Rate, Stats, SystemStatus } from "@/types/api";
import { count, date, percent } from "@/utils/format";

function Viewing() {
  const query = useQuery({ queryKey: ["analytics", "stats"], queryFn: () => api.get<Stats>("/analytics/stats") });
  if (query.isPending) return <Skeleton className="h-80 w-full" />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const s = query.data;
  const hours = Math.round(s.minutes_watched / 60);
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Movies watched" value={s.movies_watched} />
        <StatTile label="Series completed" value={s.series_completed} note={`${s.series_tracked} tracked`} />
        <StatTile label="Episodes watched" value={s.episodes_watched.toLocaleString()} />
        <StatTile label="Estimated hours" value={hours.toLocaleString()} note="From known runtimes" />
        <StatTile label="Ratings" value={s.ratings_count} note={s.average_rating === null ? "No ratings yet" : `Average ${s.average_rating}/5`} />
        <StatTile label="On watchlist" value={s.watchlist} />
        <StatTile label="Favourites" value={s.favorites} />
        <StatTile label="Reviews written" value={s.reviews} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 font-semibold">Your ratings</h2>
          {s.ratings_count ? (
            <ColumnChart label="Number of ratings per star value" data={s.rating_distribution.map((r) => ({ stars: `${r.rating}`, ratings: r.count }))} x="stars" y="ratings" />
          ) : (
            <p className="text-sm text-faint">Rate titles to see how you score them.</p>
          )}
        </Card>
        <Card>
          <h2 className="mb-3 font-semibold">Viewings per month</h2>
          {s.monthly_viewings.length ? (
            <ColumnChart label="Logged viewings per month" data={s.monthly_viewings} x="month" y="viewings" />
          ) : (
            <p className="text-sm text-faint">Log viewings to build this chart.</p>
          )}
        </Card>
      </div>
      {s.most_rewatched.length > 0 && (
        <Card>
          <h2 className="mb-2 font-semibold">Most rewatched</h2>
          <ul className="divide-y divide-line text-sm">
            {s.most_rewatched.map((r) => (
              <li key={r.id} className="flex justify-between py-2">
                <span>{r.title}</span>
                <span className="text-muted">{r.times} viewings</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

const SECTION_NAMES: Record<string, string> = {
  continue_discovering: "Continue discovering",
  movie: "Recommended movies",
  tv: "Recommended series",
  recommendations: "Recommendations page",
  hidden_gems: "Hidden gems",
  because: "Because you liked",
  daily: "Daily discovery",
};
const METRICS: [string, string][] = [
  ["precision", "Precision@K"],
  ["recall", "Recall@K"],
  ["ndcg", "NDCG@K"],
  ["diversity", "Diversity"],
  ["novelty", "Novelty"],
  ["coverage", "Coverage"],
  ["hidden_gem_rate", "Hidden gem share"],
];

function RateRow({ name, rate }: { name: string; rate: Rate }) {
  return (
    <tr className="border-t border-line">
      <th scope="row" className="py-2 pr-4 text-left font-normal">{name}</th>
      <td className="py-2 pr-4 tabular-nums">{rate.shown}</td>
      <td className="py-2 pr-4 tabular-nums">{rate.accepted}</td>
      <td className="py-2 pr-4 tabular-nums">{rate.rejected}</td>
      <td className="py-2 tabular-nums">{percent(rate.acceptance_rate, 1)}</td>
    </tr>
  );
}

function Recommender() {
  const { user } = useAuth();
  const client = useQueryClient();
  const toast = useToast();
  const query = useQuery({ queryKey: ["analytics", "performance"], queryFn: () => api.get<Performance>("/analytics/performance") });
  const evaluate = useMutation({
    mutationFn: () => api.post("/analytics/evaluate"),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["analytics", "performance"] });
      toast.success("Evaluation finished.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  if (query.isPending) return <Skeleton className="h-80 w-full" />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const p = query.data;
  const offline = p.offline_evaluation;
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Titles recommended to you" value={p.overall.shown} note={`${percent(p.catalog_coverage, 1)} of the catalogue`} />
        <StatTile label="Acceptance rate" value={percent(p.overall.acceptance_rate, 1)} note={`${p.overall.accepted} saved, liked or watched`} />
        <StatTile label="Rejected" value={p.overall.rejected} />
        <StatTile label="Hidden gem uptake" value={percent(p.hidden_gems.acceptance_rate, 1)} note={`${p.hidden_gems.shown} lesser-known shown`} />
      </div>
      <Card>
        <h2 className="mb-2 font-semibold">Response by section</h2>
        {p.overall.shown ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[30rem] text-sm">
              <thead>
                <tr className="text-left text-xs text-faint">
                  <th className="pb-2 font-normal">Section</th>
                  <th className="pb-2 font-normal">Shown</th>
                  <th className="pb-2 font-normal">Accepted</th>
                  <th className="pb-2 font-normal">Rejected</th>
                  <th className="pb-2 font-normal">Acceptance</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(p.by_section).map(([key, rate]) => <RateRow key={key} name={SECTION_NAMES[key] ?? key} rate={rate} />)}
                <RateRow name="Exploration picks" rate={p.exploration} />
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-faint">Nothing has been recommended yet.</p>
        )}
      </Card>
      <Card>
        <h2 className="font-semibold">Model</h2>
        <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div><dt className="text-xs text-faint">Embeddings</dt><dd className="break-words">{p.model.embedding_model} ({p.model.embedding_backend})</dd></div>
          <div><dt className="text-xs text-faint">Catalogue</dt><dd>{count(p.model.catalog_size, "title")}</dd></div>
          <div><dt className="text-xs text-faint">Collaborative filtering</dt><dd>{p.model.collaborative_available ? "Active" : p.model.collaborative_reason}</dd></div>
          <div>
            <dt className="text-xs text-faint">Match calibration</dt>
            <dd>{p.model.calibration.fitted ? "Fitted from feedback" : `Default mapping (${p.model.calibration.samples_available}/${p.model.calibration.samples_required} samples)`}</dd>
          </div>
        </dl>
        <div className="mt-4 flex flex-wrap gap-2">
          {Object.entries(p.model.weights).map(([k, v]) => <Chip key={k}><span className="capitalize">{k}</span> {percent(v)}</Chip>)}
        </div>
      </Card>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-semibold">Offline evaluation</h2>
            <p className="text-xs text-faint">Trains on earlier activity and checks whether later likes are predicted.</p>
          </div>
          {user?.is_admin && (
            <Button size="sm" loading={evaluate.isPending} onClick={() => evaluate.mutate()}>
              <Play className="size-3.5" /> Run evaluation
            </Button>
          )}
        </div>
        {!offline ? (
          <p className="mt-3 text-sm text-faint">No evaluation has been run yet.</p>
        ) : offline.metrics.status !== "ok" ? (
          <p className="mt-3 text-sm text-muted">Not enough history to evaluate. {offline.metrics.requirement}</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <p className="mb-2 text-xs text-faint">
              {date(offline.created_at)} &middot; {count(offline.metrics.eligible_users, "eligible user")} &middot; K = {offline.k}.
              {offline.metrics.eligible_users < 20 && " With so few users these numbers are not statistically meaningful."}
            </p>
            <table className="w-full min-w-[30rem] text-sm">
              <thead>
                <tr className="text-left text-xs text-faint">
                  <th className="pb-2 font-normal">Metric</th>
                  {Object.keys(offline.metrics.systems).map((s) => <th key={s} className="pb-2 font-normal capitalize">{s.replace("_", " ")}</th>)}
                </tr>
              </thead>
              <tbody>
                {METRICS.map(([key, label]) => (
                  <tr key={key} className="border-t border-line">
                    <th scope="row" className="py-2 text-left font-normal">{label}</th>
                    {Object.entries(offline.metrics.systems).map(([name, values]) => <td key={name} className="py-2 tabular-nums">{values[key]?.toFixed(3)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

const JOBS: [string, string][] = [
  ["preload_catalog", "Import starter catalogue"],
  ["sync_lists", "Sync provider lists"],
  ["refresh_tracked", "Refresh tracked titles"],
  ["build_ml_artifacts", "Rebuild embeddings"],
  ["analyze_sentiment", "Analyse new reviews"],
];

function System() {
  const toast = useToast();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["analytics", "system"],
    queryFn: () => api.get<SystemStatus>("/system/status"),
    refetchInterval: (q) => (q.state.data?.jobs.some((j) => j.status === "queued" || j.status === "running") ? 4000 : false),
  });
  const start = useMutation({
    mutationFn: (job_type: string) => api.post("/system/jobs", { job_type }),
    onSuccess: () => {
      toast.success("Job queued. It runs in the background.");
      client.invalidateQueries({ queryKey: ["analytics", "system"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  if (query.isPending) return <Skeleton className="h-80 w-full" />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const s = query.data;
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Movies" value={s.catalog.movies.toLocaleString()} />
        <StatTile label="TV series" value={s.catalog.tv.toLocaleString()} />
        <StatTile label="Provider reviews" value={s.catalog.provider_reviews.toLocaleString()} />
        <StatTile label="Database" value={s.database} />
      </div>
      <Card>
        <h2 className="mb-3 font-semibold">Data providers</h2>
        <ul className="divide-y divide-line">
          {s.providers.map((p) => (
            <li key={p.name} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
              <span>{p.label}</span>
              <span className="flex items-center gap-2">
                {p.last_error && <span className="text-xs text-bad">{p.last_error}</span>}
                <Chip tone={p.configured ? "good" : undefined}>
                  {p.configured ? "Configured" : p.requires_key ? "Needs API key" : p.name === "wikidata" ? "Needs contact in .env" : "Disabled"}
                </Chip>
              </span>
            </li>
          ))}
        </ul>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Machine-learning models</h2>
        <dl className="grid gap-3 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-xs text-faint">Embeddings</dt>
            <dd>{s.ml.embeddings.model ?? "Not loaded yet"}</dd>
            {s.ml.embeddings.fallback_reason && <dd className="text-xs text-accent">Fallback in use.</dd>}
          </div>
          <div>
            <dt className="text-xs text-faint">Sentiment</dt>
            <dd>{s.ml.sentiment.model ?? s.ml.sentiment.last_used ?? "Loads on first analysis"}</dd>
          </div>
        </dl>
      </Card>
      {s.is_admin && (
        <>
          <Card>
            <h2 className="mb-3 font-semibold">Maintenance</h2>
            <div className="flex flex-wrap gap-2">
              {JOBS.map(([type, label]) => (
                <Button key={type} size="sm" disabled={!s.background_jobs} loading={start.isPending && start.variables === type} onClick={() => start.mutate(type)}>
                  {label}
                </Button>
              ))}
            </div>
            {!s.background_jobs && <p className="mt-2 text-xs text-faint">Background jobs are disabled in the configuration.</p>}
            {s.jobs.length > 0 && (
              <ul className="mt-4 divide-y divide-line text-xs">
                {s.jobs.map((j) => (
                  <li key={j.id} className="flex flex-wrap justify-between gap-2 py-1.5">
                    <span>{j.type.replace(/_/g, " ")}</span>
                    <span className={j.status === "failed" ? "text-bad" : "text-muted"}>
                      {j.status}
                      {j.error ? `: ${j.error}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <h2 className="mb-3 font-semibold">Recent provider syncs</h2>
            {s.sync_logs.length ? (
              <ul className="divide-y divide-line text-xs">
                {s.sync_logs.map((l) => (
                  <li key={`${l.at}-${l.operation}`} className="flex flex-wrap justify-between gap-2 py-1.5">
                    <span>{l.provider} &middot; {l.operation}</span>
                    <span className={l.status === "failed" ? "text-bad" : "text-muted"}>
                      {l.status} ({l.items}) {l.message}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-faint">No syncs recorded.</p>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

export default function Analytics() {
  useDocumentTitle("Analytics");
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "viewing";
  return (
    <div>
      <PageHeader title="Analytics" description="Your viewing in numbers, and how well the recommendations are doing." />
      <Tabs value={tab} onChange={(value) => setParams({ tab: value })} tabs={[{ value: "viewing", label: "Viewing" }, { value: "recommender", label: "Recommendation performance" }, { value: "system", label: "System status" }]}>
        {tab === "viewing" && <Viewing />}
        {tab === "recommender" && <Recommender />}
        {tab === "system" && <System />}
      </Tabs>
    </div>
  );
}
