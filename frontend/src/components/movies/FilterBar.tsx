import { useQuery } from "@tanstack/react-query";
import { SlidersHorizontal, X } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { Button } from "@/components/common/Button";
import { Field, Input, Select, Switch } from "@/components/common";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import type { Facets, MediaType } from "@/types/api";

export const FILTER_KEYS = [
  "q", "media_type", "genres", "language", "country", "year_min", "year_max", "rating_min",
  "runtime_max", "runtime_min", "seasons_min", "seasons_max", "episodes_min", "episodes_max",
  "popularity", "certification", "streaming_provider", "region", "series_kind", "hide_seen",
  "sort", "page",
] as const;

/** Filters live in the URL so results can be bookmarked and survive navigation. */
export function useFilters() {
  const [params, setParams] = useSearchParams();
  const filters: Record<string, string> = {};
  for (const key of FILTER_KEYS) {
    const value = params.get(key);
    if (value) filters[key] = value;
  }
  const set = (key: string, value: string) => {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(key, value);
        else next.delete(key);
        if (key !== "page") next.delete("page");
        return next;
      },
      { replace: true },
    );
  };
  const clear = () =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        FILTER_KEYS.forEach((k) => k !== "media_type" && next.delete(k));
        return next;
      },
      { replace: true },
    );
  const active = Object.keys(filters).filter((k) => !["sort", "page", "media_type", "q"].includes(k)).length;
  return { filters, set, clear, active };
}

const SORTS = [
  { value: "relevance", label: "Relevance" },
  { value: "match", label: "Best match for me" },
  { value: "popularity", label: "Popularity" },
  { value: "rating", label: "Rating" },
  { value: "release_date", label: "Newest" },
  { value: "oldest", label: "Oldest" },
  { value: "title", label: "Title A–Z" },
];

export function FilterBar({ mediaType, chooseType }: { mediaType?: MediaType; chooseType?: boolean }) {
  const { filters, set, clear, active } = useFilters();
  const homeRegion = useAuth().user?.region ?? "";
  const [open, setOpen] = useState(active > 0);
  const type = mediaType ?? (filters.media_type as MediaType | undefined);
  const facets = useQuery({
    queryKey: ["facets", type ?? "all"],
    queryFn: () => api.get<Facets>("/search/facets", { media_type: type }),
    staleTime: 5 * 60_000,
  });
  const data = facets.data;
  const counted = (options: Facets["genres"] = []) =>
    options.map((o) => ({ value: o.value, label: `${o.label} (${o.count})` }));
  const number = (key: string, label: string, min = 0, max = 100000, step = 1) => (
    <Field label={label}>
      {(id) => (
        <Input
          id={id}
          type="number"
          inputMode="numeric"
          min={min}
          max={max}
          step={step}
          value={filters[key] ?? ""}
          onChange={(e) => set(key, e.target.value)}
        />
      )}
    </Field>
  );
  const select = (key: string, label: string, options: { value: string; label: string }[]) => (
    <Field label={label}>
      {(id) => (
        <Select id={id} placeholder="Any" options={options} value={filters[key] ?? ""} onChange={(e) => set(key, e.target.value)} />
      )}
    </Field>
  );

  return (
    <div className="mb-6">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-48 flex-1 sm:max-w-xs">
          <Input
            aria-label="Filter by title"
            placeholder="Filter by title"
            value={filters.q ?? ""}
            onChange={(e) => set("q", e.target.value)}
          />
        </div>
        {chooseType && (
          <Select
            aria-label="Type"
            className="w-36"
            placeholder="All types"
            options={[
              { value: "movie", label: "Movies" },
              { value: "tv", label: "TV series" },
            ]}
            value={filters.media_type ?? ""}
            onChange={(e) => set("media_type", e.target.value)}
          />
        )}
        <Select
          aria-label="Sort by"
          className="w-48"
          options={SORTS}
          value={filters.sort ?? "relevance"}
          onChange={(e) => set("sort", e.target.value)}
        />
        <Button onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          <SlidersHorizontal className="size-4" /> Filters{active ? ` (${active})` : ""}
        </Button>
        {active > 0 && (
          <Button variant="ghost" onClick={clear}>
            <X className="size-4" /> Clear
          </Button>
        )}
      </div>
      {open && (
        <div className="mt-3 grid gap-4 rounded-2xl border border-line bg-surface p-4 sm:grid-cols-2 lg:grid-cols-4">
          {select("genres", "Genre", counted(data?.genres))}
          {select("language", "Language", counted(data?.languages))}
          {select("country", "Country", counted(data?.countries))}
          {select("certification", "Certification", counted(data?.certifications))}
          {number("year_min", "Released from", data?.year_min ?? 1870, data?.year_max ?? 2100)}
          {number("year_max", "Released until", data?.year_min ?? 1870, data?.year_max ?? 2100)}
          {number("rating_min", "Minimum rating (0–10)", 0, 10, 0.5)}
          {select("popularity", "Popularity", [
            { value: "popular", label: "Popular" },
            { value: "niche", label: "Lesser-known" },
          ])}
          {type !== "tv" && number("runtime_min", "Minimum minutes")}
          {type !== "tv" && number("runtime_max", "Maximum minutes")}
          {type !== "movie" && number("seasons_min", "Minimum seasons")}
          {type !== "movie" && number("seasons_max", "Maximum seasons")}
          {type !== "movie" && number("episodes_min", "Minimum episodes")}
          {type !== "movie" && number("episodes_max", "Maximum episodes")}
          {type !== "movie" &&
            select("series_kind", "Series kind", [
              { value: "limited", label: "Limited series" },
              { value: "long_running", label: "Long-running" },
              { value: "completed", label: "Completed" },
              { value: "airing", label: "Currently airing" },
            ])}
          {data?.streaming_providers.length ? (
            <>
              {select("streaming_provider", "Streaming provider", counted(data.streaming_providers))}
              <Field label="Streaming country" hint="Applies to the chosen provider.">
                {(id) => (
                  <Select
                    id={id}
                    value={filters.region ?? homeRegion}
                    /* The user's own region is offered even when it has no data yet. */
                    options={
                      !homeRegion || data.streaming_regions.some((r) => r.value === homeRegion)
                        ? data.streaming_regions
                        : [{ value: homeRegion, label: homeRegion }, ...data.streaming_regions]
                    }
                    onChange={(e) => set("region", e.target.value)}
                  />
                )}
              </Field>
            </>
          ) : (
            <Field label="Streaming provider" hint="Needs TMDB in full mode.">
              {(id) => <Select id={id} disabled options={[]} placeholder="No data" />}
            </Field>
          )}
          <div className="flex items-end pb-2">
            <Switch label="Hide titles I have seen or rated" checked={filters.hide_seen === "true"} onChange={(v) => set("hide_seen", v ? "true" : "")} />
          </div>
        </div>
      )}
    </div>
  );
}
