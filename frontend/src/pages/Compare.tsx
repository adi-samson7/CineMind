import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { Button } from "@/components/common/Button";
import { Card, ErrorState, Input, PageHeader, Select, Skeleton } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { Poster } from "@/components/movies/Poster";
import { MatchBadge } from "@/components/recommendations/MatchBadge";
import { SentimentTag } from "@/components/sentiment/SentimentPanel";
import { useDebounce, useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import { compareStore, MAX_COMPARE, useCompare } from "@/store/compare";
import type { ComparisonItem, MediaType, Paged } from "@/types/api";
import { count, href, runtime } from "@/utils/format";

function Adder() {
  const entries = useCompare();
  const [text, setText] = useState("");
  const [type, setType] = useState<MediaType>(entries[0]?.media_type ?? "movie");
  const locked = entries[0]?.media_type;
  const media = locked ?? type;
  const query = useDebounce(text.trim(), 250);
  const toast = useToast();
  const results = useQuery({
    queryKey: ["picker", "compare", query, media],
    queryFn: () => api.get<Paged>("/search", { q: query, media_type: media, page_size: 6 }),
    enabled: query.length >= 2,
  });
  const matches = (results.data?.items ?? []).filter((i) => !entries.some((e) => e.id === i.id));
  if (entries.length >= MAX_COMPARE) return <p className="text-sm text-faint">You can compare up to {MAX_COMPARE} titles.</p>;
  return (
    <div className="max-w-xl">
      <div className="flex gap-2">
        <Select aria-label="Type" className="w-36" disabled={!!locked} value={media} onChange={(e) => setType(e.target.value as MediaType)} options={[{ value: "movie", label: "Movies" }, { value: "tv", label: "TV series" }]} />
        <Input aria-label="Search for a title to compare" placeholder="Add a title to compare" value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      {text.trim().length >= 2 && query.length >= 2 && results.data && (
        <ul className="mt-2 divide-y divide-line rounded-xl border border-line bg-surface">
          {matches.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-surface-2"
                  onClick={() => {
                    const problem = compareStore.toggle({ id: item.id, title: item.title, media_type: item.media_type });
                    if (problem) toast.error(problem);
                    else setText("");
                  }}
                >
                  <span>{item.title}</span>
                  <span className="text-xs text-faint">{item.year}</span>
                </button>
              </li>
            ))}
          {matches.length === 0 && <li className="px-3 py-2 text-sm text-faint">No other titles found.</li>}
        </ul>
      )}
    </div>
  );
}

function Table({ items }: { items: ComparisonItem[] }) {
  const rows: [string, (i: ComparisonItem) => ReactNode][] = [
    ["Your match", (i) => (i.match === null ? "Not enough data" : <MatchBadge match={i.match} />)],
    ["Rating", (i) => (i.vote_average === null ? "Not rated" : `${i.vote_average.toFixed(1)}/10 (${i.vote_count?.toLocaleString() ?? "?"} votes)`)],
    ["IMDb", (i) => i.imdb_rating?.toFixed(1) ?? "–"],
    ["Genres", (i) => i.genres.join(", ") || "–"],
    [items[0].media_type === "movie" ? "Runtime" : "Length", (i) => (i.media_type === "movie" ? (runtime(i.runtime_minutes) ?? "–") : i.number_of_seasons ? `${count(i.number_of_seasons, "season")}, ${count(i.number_of_episodes ?? 0, "episode")}` : "–")],
    ["Released", (i) => i.year ?? "–"],
    ["Language", (i) => i.language_name ?? i.original_language ?? "–"],
    [items[0].media_type === "movie" ? "Director" : "Creator", (i) => i.directors.slice(0, 3).join(", ") || "–"],
    ["Cast", (i) => i.cast.slice(0, 5).join(", ") || "–"],
    ["Popularity", (i) => `Top ${Math.max(1, 100 - i.popularity_percentile)}% of catalogue`],
    ["Audience sentiment", (i) => (i.sentiment?.overall_label ? <SentimentTag label={i.sentiment.overall_label} /> : "No analysed reviews")],
    ["Review split", (i) => (i.sentiment?.analyzed_reviews ? `${i.sentiment.positive_pct}% positive, ${i.sentiment.mixed_pct}% mixed, ${i.sentiment.negative_pct}% negative (${i.sentiment.analyzed_reviews})` : "–")],
    ["Story traits", (i) => i.traits.slice(0, 4).map((t) => t.label).join(", ") || "–"],
    ["Why for you", (i) => i.explanations.slice(0, 2).map((e) => <p key={e.text} className="mb-1">{e.text}</p>)],
  ];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" style={{ minWidth: `${9 + items.length * 13}rem` }}>
        <thead>
          <tr>
            <th className="w-36" />
            {items.map((item) => (
              <th key={item.id} scope="col" className="p-3 text-left align-bottom">
                <Poster src={item.poster_url} title={item.title} year={item.year} className="mb-2 w-28" />
                <Link to={href(item)} className="font-display text-base hover:text-accent">
                  {item.title}
                </Link>
                <button type="button" className="ml-2 align-middle text-faint hover:text-bad" aria-label={`Remove ${item.title}`} onClick={() => compareStore.toggle({ id: item.id, title: item.title, media_type: item.media_type })}>
                  <X className="size-4" />
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, render]) => (
            <tr key={label} className="border-t border-line align-top">
              <th scope="row" className="py-2.5 pr-3 text-left text-xs font-normal text-faint">{label}</th>
              {items.map((item) => <td key={item.id} className="p-2.5">{render(item)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Compare() {
  useDocumentTitle("Compare");
  const entries = useCompare();
  const ids = entries.map((e) => e.id);
  const query = useQuery({
    queryKey: ["compare", ids],
    queryFn: () => api.post<{ items: ComparisonItem[]; verdict: string }>("/compare", { title_ids: ids }),
    enabled: ids.length >= 2,
  });
  return (
    <div>
      <PageHeader title="Compare" description="Put two to four movies, or series, side by side against your taste." actions={entries.length > 0 && <Button variant="ghost" onClick={compareStore.clear}>Clear all</Button>} />
      <Adder />
      <div className="mt-6">
        {ids.length < 2 ? (
          <p className="text-sm text-muted">
            {ids.length === 1 ? `Selected: ${entries[0].title}. Add one more.` : "Add titles above, or use the compare button on any title."}
          </p>
        ) : query.isPending ? (
          <Skeleton className="h-96 w-full" />
        ) : query.isError ? (
          <ErrorState error={query.error} retry={() => query.refetch()} />
        ) : (
          <>
            <Card className="mb-5 border-accent/30">
              <p className="text-xs font-semibold text-accent">Against your taste</p>
              <p className="font-display mt-1 text-lg">{query.data.verdict}</p>
            </Card>
            <Table items={query.data.items} />
          </>
        )}
      </div>
    </div>
  );
}
