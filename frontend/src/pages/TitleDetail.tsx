import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Play, RefreshCw, Star, User } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { Button } from "@/components/common/Button";
import { Card, Chip, EmptyState, ErrorState, Select, Skeleton } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { Poster } from "@/components/movies/Poster";
import { TitleRow } from "@/components/movies/TitleLists";
import { MATCH_NOTE } from "@/components/recommendations/MatchBadge";
import { Reviews } from "@/components/sentiment/Reviews";
import { SentimentPanel } from "@/components/sentiment/SentimentPanel";
import { SeasonList } from "@/components/tv/SeasonList";
import { TitleActions } from "@/components/watchlist/TitleActions";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { MediaType, PersonRef, TitleCard, TitleDetail as Detail, TitleMatch } from "@/types/api";
import { count, date, runtime, safeUrl } from "@/utils/format";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="mt-12">
      <h2 className="mb-4 text-xl font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function People({ label, people }: { label: string; people: PersonRef[] }) {
  if (!people.length) return null;
  return (
    <div>
      <dt className="text-xs text-faint">{label}</dt>
      <dd className="mt-0.5 text-sm">
        {people.slice(0, 5).map((p, i) => (
          <span key={p.id}>
            {i > 0 && ", "}
            <Link to={`/person/${p.id}`} className="hover:text-accent">
              {p.name}
            </Link>
          </span>
        ))}
      </dd>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  if (value === null || value === undefined || value === "") return null;
  return (
    <div>
      <dt className="text-xs text-faint">{label}</dt>
      <dd className="mt-0.5 text-sm">{value}</dd>
    </div>
  );
}

function MatchPanel({ id }: { id: number }) {
  const query = useQuery({
    queryKey: ["title-match", id],
    queryFn: () => api.get<TitleMatch>(`/titles/${id}/match`),
  });
  if (query.isPending) return <Skeleton className="h-40 w-full rounded-2xl" />;
  if (query.isError) return null;
  const data = query.data;
  return (
    <Card>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-semibold">Why this might suit you</h2>
        {data.match !== null && (
          <p className="text-3xl font-semibold text-accent" title={MATCH_NOTE}>
            {data.match}%<span className="ml-1 text-xs font-normal text-faint">taste match</span>
          </p>
        )}
      </div>
      {data.match === null ? (
        <p className="mt-2 text-sm text-muted">
          Rate a few titles or <Link to="/onboarding" className="text-accent underline">set your preferences</Link> to get a match score.
        </p>
      ) : (
        <ul className="mt-3 space-y-2 text-sm">
          {data.explanations.map((e) => (
            <li key={e.text} className="border-l-2 border-accent/60 pl-3">
              {e.text}
            </li>
          ))}
        </ul>
      )}
      {data.traits.length > 0 && (
        <div className="mt-4">
          <p className="mb-2 text-xs text-faint">Story traits detected</p>
          <div className="flex flex-wrap gap-2">
            {data.traits.slice(0, 7).map((t) => (
              <span key={t.id} title={t.evidence.join("; ") || "Detected from the description"}>
                <Chip tone={t.affinity > 0.15 ? "good" : t.affinity < -0.15 ? "bad" : undefined}>
                  {t.label}
                  {t.affinity > 0.15 && <span className="sr-only"> (you tend to like this)</span>}
                  {t.affinity < -0.15 && <span className="sr-only"> (you tend to dislike this)</span>}
                </Chip>
              </span>
            ))}
          </div>
        </div>
      )}
      {data.match !== null && (
        <details className="mt-4 text-xs text-faint">
          <summary>How this score is built</summary>
          <p className="mt-2">{data.note}</p>
          <table className="mt-2">
            <tbody>
              {Object.entries(data.components).map(([name, value]) => (
                <tr key={name}>
                  <th scope="row" className="pr-6 text-left font-normal capitalize">{name}</th>
                  <td className="tabular-nums">{Math.round(value * 100)}/100</td>
                  <td className="pl-4 tabular-nums">weight {Math.round((data.weights[name] ?? 0) * 100)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </Card>
  );
}

function Videos({ videos }: { videos: Detail["videos"] }) {
  const [playing, setPlaying] = useState<string | null>(null);
  const shown = videos.filter((v) => v.site === "YouTube").slice(0, 6);
  if (!shown.length) return <p className="text-sm text-faint">No trailers or videos are available from the configured providers.</p>;
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {shown.map((v) => (
        <li key={v.key}>
          <div className="aspect-video overflow-hidden rounded-xl border border-line bg-surface-2">
            {playing === v.key ? (
              <iframe
                title={v.name}
                src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(v.key)}?autoplay=1`}
                allow="autoplay; encrypted-media; picture-in-picture"
                allowFullScreen
                referrerPolicy="strict-origin-when-cross-origin"
                className="size-full"
              />
            ) : (
              // The third-party player loads only after an explicit click.
              <button type="button" onClick={() => setPlaying(v.key)} className="flex size-full flex-col items-center justify-center gap-2 text-muted hover:text-ink" aria-label={`Play ${v.name} on YouTube`}>
                <Play className="size-10 fill-current" />
                <span className="px-3 text-xs">Play on YouTube</span>
              </button>
            )}
          </div>
          <p className="mt-1.5 truncate text-sm">{v.name}</p>
          <p className="text-xs text-faint">{v.type}{v.official ? " · Official" : ""}</p>
        </li>
      ))}
    </ul>
  );
}

interface Streaming {
  country: string;
  available_countries: string[];
  status: "ok" | "no_data" | "not_configured";
  items: { provider: string; type: string; source: string; updated_at: string; link: string | null }[];
}

function StreamingPanel({ id }: { id: number }) {
  const [country, setCountry] = useState("");
  const query = useQuery({
    queryKey: ["streaming", id, country],
    queryFn: () => api.get<Streaming>(`/titles/${id}/streaming`, { country }),
  });
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const data = query.data;
  return (
    <div>
      {data.available_countries.length > 0 && (
        <Select aria-label="Country" className="mb-3 w-40" value={data.country} onChange={(e) => setCountry(e.target.value)} options={[...new Set([data.country, ...data.available_countries])].map((c) => ({ value: c, label: c }))} />
      )}
      {data.status === "ok" ? (
        <>
          <ul className="flex flex-wrap gap-2">
            {data.items.map((s) => (
              <li key={`${s.provider}-${s.type}`}>
                <a href={safeUrl(s.link)} target="_blank" rel="noreferrer noopener" className="block rounded-xl border border-line bg-surface px-4 py-2.5 text-sm hover:border-line-strong">
                  <span className="font-medium">{s.provider}</span>
                  <span className="block text-xs text-faint">
                    {s.type.replace(/_/g, " ")} &middot; {data.country}
                  </span>
                </a>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-faint">
            Source: {data.items[0].source}. Last updated {date(data.items[0].updated_at)}.
          </p>
        </>
      ) : (
        <p className="text-sm text-faint">
          {data.status === "not_configured"
            ? "Streaming availability needs TMDB credentials. CineMind never guesses where a title is available."
            : `No availability data is recorded for ${data.country}.`}
        </p>
      )}
    </div>
  );
}

function Similar({ id }: { id: number }) {
  const query = useQuery({
    queryKey: ["recommendations", "similar", id],
    queryFn: () =>
      api.get<{
        items: TitleCard[];
        story_matches: TitleCard[];
        provider_related: TitleCard[];
        collection: { name: string | null; items: TitleCard[] } | null;
      }>(`/titles/${id}/similar`),
  });
  if (query.isPending) return <Skeleton className="mt-12 h-64 w-full" />;
  if (query.isError) return null;
  const { items, story_matches, provider_related, collection } = query.data;
  return (
    <div className="mt-12">
      {collection && (
        <TitleRow title={`More from ${collection.name ?? "this collection"}`} items={collection.items} />
      )}
      {items.length > 0 && <TitleRow title="Similar titles" subtitle="By themes, people, genres and story." items={items} />}
      {story_matches.length > 0 && <TitleRow title="Similar in story" subtitle="Closest in meaning, even across genres." items={story_matches} />}
      {provider_related.length > 0 && <TitleRow title="Related on the provider" items={provider_related} />}
    </div>
  );
}

export default function TitleDetail({ media }: { media: MediaType }) {
  const id = Number(useParams().id);
  const client = useQueryClient();
  const toast = useToast();
  const base = media === "movie" ? "/movies" : "/tv";
  const key = ["title", id, media];
  const query = useQuery({
    queryKey: key,
    queryFn: () => api.get<Detail>(`${base}/${id}`),
    enabled: Number.isInteger(id),
  });
  const refresh = useMutation({
    mutationFn: () => api.post<Detail>(`/titles/${id}/refresh`),
    onSuccess: (data) => {
      client.setQueryData(key, data);
      client.invalidateQueries({ queryKey: ["season", id] });
      client.invalidateQueries({ queryKey: ["sentiment", id] });
      client.invalidateQueries({ queryKey: ["reviews", id] });
      if (!data.warning) toast.success("Details are up to date.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  useDocumentTitle(query.data?.title ?? "");

  if (!Number.isInteger(id)) return <EmptyState title="Title not found" />;
  if (query.isPending) {
    return (
      <div role="status" aria-label="Loading title">
        <Skeleton className="h-96 w-full rounded-3xl" />
        <Skeleton className="mt-6 h-6 w-1/2" />
        <Skeleton className="mt-3 h-24 w-full" />
      </div>
    );
  }
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const t = query.data;
  const creators = t.media_type === "movie" ? t.directors : t.creators;

  return (
    <article>
      {t.warning && (
        <p role="alert" className="mb-4 rounded-xl border border-accent/40 bg-accent/10 px-4 py-3 text-sm">
          {t.warning}
        </p>
      )}
      <div className="relative -mx-4 -mt-6 overflow-hidden md:-mx-8">
        {t.backdrop_url && (
          <>
            <img src={t.backdrop_url} alt="" referrerPolicy="no-referrer" className="absolute inset-0 size-full object-cover object-top" />
            <div className="absolute inset-0 bg-gradient-to-t from-bg via-bg/80 to-bg/30" />
          </>
        )}
        <div className={`relative flex flex-col gap-6 px-4 pb-4 sm:flex-row sm:items-end md:px-8 ${t.backdrop_url ? "pt-10 md:pt-24" : "pt-6"}`}>
          <Poster src={t.poster_url} title={t.title} year={t.year} eager className="w-40 shrink-0 shadow-2xl sm:w-52" />
          <div className="min-w-0">
            <h1 className="text-3xl font-semibold md:text-5xl">{t.title}</h1>
            {t.original_title && t.original_title !== t.title && <p className="mt-1 text-muted">{t.original_title}</p>}
            {t.tagline && <p className="mt-2 italic text-muted">{t.tagline}</p>}
            <p className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
              <span>{t.media_type === "movie" ? "Movie" : "TV series"}</span>
              {t.year && <span>{t.year}</span>}
              {t.media_type === "movie" && runtime(t.runtime_minutes) && <span>{runtime(t.runtime_minutes)}</span>}
              {t.number_of_seasons && <span>{count(t.number_of_seasons, "season")}</span>}
              {t.number_of_episodes && <span>{count(t.number_of_episodes, "episode")}</span>}
              {t.certification && <span className="rounded border border-line-strong px-1.5 text-xs">{t.certification}</span>}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {t.genres.map((g) => <Chip key={g}>{g}</Chip>)}
            </div>
            <div className="mt-4 flex flex-wrap gap-5">
              {t.vote_average !== null ? (
                <p className="flex items-center gap-2">
                  <Star className="size-5 fill-accent text-accent" aria-hidden />
                  <span className="text-xl font-semibold">{t.vote_average.toFixed(1)}</span>
                  <span className="text-xs text-faint">
                    {t.rating_source?.toUpperCase()}
                    {t.vote_count ? ` · ${t.vote_count.toLocaleString()} votes` : ""}
                  </span>
                </p>
              ) : (
                <p className="text-sm text-faint">No audience rating from the configured providers.</p>
              )}
              {t.imdb_rating !== null && (
                <p className="flex items-center gap-2">
                  <span className="text-xl font-semibold">{t.imdb_rating.toFixed(1)}</span>
                  <span className="text-xs text-faint">IMDb{t.imdb_votes ? ` · ${t.imdb_votes.toLocaleString()} votes` : ""}</span>
                </p>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="mt-6 grid gap-8 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-6">
          <TitleActions key={t.id} title={t} />
          <div>
            <h2 className="mb-2 text-xl font-semibold">Overview</h2>
            <p className="max-w-3xl leading-relaxed text-ink/85">{t.overview || "No description is available."}</p>
          </div>
          <dl className="grid gap-4 sm:grid-cols-2 md:grid-cols-3">
            <People label={t.media_type === "movie" ? "Director" : "Created by"} people={creators} />
            <People label="Writers" people={t.writers} />
            <People label="Producers" people={t.crew.filter((p) => p.jobs?.some((j) => j.includes("Producer")))} />
            <Fact label="Original language" value={t.language_name ?? t.original_language} />
            <Fact label="Countries" value={t.countries.map((c) => c.name).join(", ")} />
            <Fact label="Status" value={t.status} />
            {t.media_type === "movie" ? (
              <Fact label="Release date" value={t.release_date && date(t.release_date)} />
            ) : (
              <>
                <Fact label="First aired" value={t.tv?.first_air_date && date(t.tv.first_air_date)} />
                <Fact label="Last aired" value={t.tv?.last_air_date && date(t.tv.last_air_date)} />
                <Fact label="Next episode" value={t.tv?.next_episode_date && date(t.tv.next_episode_date)} />
                <Fact label="Episode runtime" value={runtime(t.tv?.episode_runtime)} />
                <Fact label="Networks" value={t.networks.map((n) => n.name).join(", ")} />
              </>
            )}
            <Fact label="Production" value={t.companies.map((c) => c.name).join(", ")} />
            <Fact label="Collection" value={t.movie?.collection_name} />
          </dl>
        </div>
        <aside className="space-y-4">
          <MatchPanel id={t.id} />
        </aside>
      </div>

      {t.media_type === "tv" && (
        <Section title="Seasons and episodes">
          <SeasonList titleId={t.id} seasons={t.seasons} progress={t.progress} />
        </Section>
      )}

      <Section title="Cast">
        {t.cast.length ? (
          <ul className="scrollbar-none flex gap-4 overflow-x-auto pb-1">
            {t.cast.map((p) => (
              <li key={`${p.id}-${p.character}`} className="w-28 shrink-0 text-center">
                <Link to={`/person/${p.id}`} className="group block">
                  <span className="mx-auto flex size-20 items-center justify-center overflow-hidden rounded-full bg-surface-2">
                    {p.profile_url ? (
                      <img src={p.profile_url} alt="" loading="lazy" referrerPolicy="no-referrer" className="size-full object-cover" />
                    ) : (
                      <User className="size-7 text-faint" aria-hidden />
                    )}
                  </span>
                  <span className="mt-2 block text-sm group-hover:text-accent">{p.name}</span>
                </Link>
                <span className="block text-xs text-faint">{p.character}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-faint">Cast information is not available.</p>
        )}
      </Section>

      <Section title="Trailers and videos">
        <Videos videos={t.videos} />
      </Section>
      <Section title="Where to watch">
        <StreamingPanel id={t.id} />
      </Section>
      <Section title="Audience sentiment">
        <SentimentPanel titleId={t.id} />
      </Section>
      <Section title="Reviews">
        <Reviews titleId={t.id} own={t.state.review} />
      </Section>
      <Similar id={t.id} />

      {t.keywords.length > 0 && (
        <Section title="Themes and keywords">
          <div className="flex flex-wrap gap-2">
            {t.keywords.slice(0, 30).map((k) => <Chip key={k}>{k}</Chip>)}
          </div>
        </Section>
      )}

      <div className="mt-10 flex flex-wrap items-center justify-between gap-3 text-xs text-faint">
        <div>
          {t.attribution.map((a) => <p key={a}>{a}</p>)}
          {t.details_fetched_at && <p>Details saved {date(t.details_fetched_at)}.</p>}
        </div>
        <div className="flex gap-2">
          {safeUrl(t.homepage) && (
            <Button asChild size="sm" variant="ghost">
              <a href={safeUrl(t.homepage)} target="_blank" rel="noreferrer noopener">
                <ExternalLink className="size-3.5" /> Official site
              </a>
            </Button>
          )}
          <Button size="sm" variant="ghost" loading={refresh.isPending} onClick={() => refresh.mutate()}>
            <RefreshCw className="size-3.5" /> Refresh details
          </Button>
        </div>
      </div>
    </article>
  );
}
