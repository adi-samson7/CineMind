/** Person page, credits and the not-found screen. */
import { useQuery } from "@tanstack/react-query";
import { User } from "lucide-react";
import { Link, useParams } from "react-router";
import { Button } from "@/components/common/Button";
import { Card, EmptyState, ErrorState, GridSkeleton, PageHeader } from "@/components/common";
import { TitleGrid } from "@/components/movies/TitleLists";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { TitleCard } from "@/types/api";
import { count } from "@/utils/format";

export function Person() {
  const { id } = useParams();
  const query = useQuery({
    queryKey: ["search", "person", id],
    queryFn: () => api.get<{ name: string; profile_url: string | null; known_for: string | null; titles: TitleCard[] }>(`/people/${id}`),
  });
  useDocumentTitle(query.data?.name ?? "Person");
  if (query.isPending) return <GridSkeleton count={6} />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const person = query.data;
  return (
    <div>
      <header className="mb-8 flex items-center gap-5">
        <span className="flex size-24 items-center justify-center overflow-hidden rounded-full bg-surface-2">
          {person.profile_url ? <img src={person.profile_url} alt={person.name} referrerPolicy="no-referrer" className="size-full object-cover" /> : <User className="size-9 text-faint" aria-hidden />}
        </span>
        <div>
          <h1 className="text-3xl font-semibold">{person.name}</h1>
          <p className="mt-1 text-sm text-muted">
            {[person.known_for, `${count(person.titles.length, "title")} in your catalogue`].filter(Boolean).join(" · ")}
          </p>
        </div>
      </header>
      <TitleGrid items={person.titles} />
    </div>
  );
}

interface Attribution {
  tmdb_notice: string;
  providers: { name: string; label: string; attribution: string; homepage: string; configured: boolean }[];
  streaming: string;
}

export function About() {
  useDocumentTitle("About and credits");
  const query = useQuery({ queryKey: ["attribution"], queryFn: () => api.get<Attribution>("/system/attribution") });
  return (
    <div className="max-w-3xl">
      <PageHeader title="About and credits" description="CineMind is a personal, non-commercial discovery app. It does not stream or download any content." />
      <Card className="mb-6">
        <h2 className="font-semibold">The Movie Database (TMDB)</h2>
        <a href="https://www.themoviedb.org" target="_blank" rel="noreferrer noopener" className="my-4 inline-block">
          <img src="/tmdb-logo.svg" alt="The Movie Database (TMDB) logo" className="h-5 w-auto" />
        </a>
        <p className="text-sm">This product uses the TMDB API but is not endorsed or certified by TMDB.</p>
      </Card>
      {query.isError && <ErrorState error={query.error} retry={() => query.refetch()} />}
      <Card>
        <h2 className="mb-3 font-semibold">Data providers</h2>
        <ul className="space-y-4">
          {query.data?.providers.filter((p) => p.name !== "tmdb").map((p) => (
            <li key={p.name}>
              <a href={p.homepage} target="_blank" rel="noreferrer noopener" className="font-medium hover:text-accent">
                {p.label}
              </a>
              <span className="ml-2 text-xs text-faint">{p.configured ? "in use" : "not configured"}</span>
              <p className="mt-0.5 text-sm text-muted">{p.attribution}</p>
            </li>
          ))}
        </ul>
        {query.data && <p className="mt-4 text-sm text-muted">{query.data.streaming}</p>}
      </Card>
      <p className="mt-6 text-sm text-faint">
        Match percentages are internal estimates of preference fit. Review sentiment is produced by an
        automated model and can be wrong.
      </p>
    </div>
  );
}

export function NotFound() {
  useDocumentTitle("Not found");
  return (
    <EmptyState
      title="This page does not exist"
      description="The address may be mistyped, or the page has moved."
      action={<Button asChild variant="primary"><Link to="/">Go home</Link></Button>}
    />
  );
}
