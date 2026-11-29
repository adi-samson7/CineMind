import { useMutation, useQuery } from "@tanstack/react-query";
import { Moon, Search, Sparkles, Wand2 } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { Button } from "@/components/common/Button";
import { Card, Chip, EmptyState, ErrorState, Field, GridSkeleton, Input, PageHeader, Select, Tabs } from "@/components/common";
import { FilterBar } from "@/components/movies/FilterBar";
import { Poster } from "@/components/movies/Poster";
import { SearchResults } from "@/components/movies/SearchResults";
import { TitleGrid } from "@/components/movies/TitleLists";
import { MatchBadge } from "@/components/recommendations/MatchBadge";
import { usePreferenceOptions } from "@/components/recommendations/PreferenceFields";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { TitleCard } from "@/types/api";
import { href, subtitle } from "@/utils/format";

const EXAMPLES = [
  "Intelligent science fiction movies released after 2015",
  "Underrated Korean crime thrillers",
  "A short mystery series with a satisfying ending",
  "Dark psychological dramas with excellent character development",
  "Something completely different from what I usually watch",
];

const MODES: [string, string][] = [
  ["tonight", "Something for tonight"],
  ["hidden-gems", "Hidden gems"],
  ["similar-favorites", "Similar to my favourites"],
  ["outside-comfort-zone", "Outside my comfort zone"],
  ["acclaimed", "Critically acclaimed"],
  ["underrated", "Underrated"],
  ["decade", "Best of a decade"],
  ["international", "International cinema"],
  ["short-movies", "Short movies"],
  ["limited-series", "Limited series"],
  ["completed-series", "Completed series"],
];

interface Discovery {
  interpretation: string[];
  relaxed: string[];
  unresolved_reference: string | null;
  method: string;
  items: TitleCard[];
}

function AskTab() {
  const [params, setParams] = useSearchParams();
  const asked = params.get("ask") ?? "";
  const [text, setText] = useState(asked);
  useEffect(() => setText(asked), [asked]);
  const result = useQuery({
    queryKey: ["discover", asked],
    queryFn: () => api.post<Discovery>("/search/discover", { query: asked }),
    enabled: asked.length >= 3,
  });
  const ask = (query: string) => setParams({ ask: query });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (text.trim().length >= 3) ask(text.trim());
  };

  return (
    <div>
      <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row">
        <Input
          aria-label="Describe what you want to watch"
          placeholder="Describe what you want to watch"
          className="h-12 text-base"
          maxLength={300}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" variant="primary" size="lg" className="h-12" loading={result.isFetching}>
          <Wand2 className="size-4" /> Find
        </Button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">
        {EXAMPLES.map((example) => (
          <Chip key={example} onClick={() => ask(example)}>
            {example}
          </Chip>
        ))}
      </div>

      <div className="mt-8">
        {asked.length < 3 && (
          <EmptyState
            icon={<Sparkles className="size-8" />}
            title="Ask in your own words"
            description="Mention a genre, language, era, mood, length or a title you liked. It runs locally, with no paid AI service."
          />
        )}
        {result.isLoading && <GridSkeleton count={6} />}
        {result.isError && <ErrorState error={result.error} retry={() => result.refetch()} />}
        {result.data && (
          <>
            <div className="mb-5 space-y-2" role="status">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm text-muted">Understood as:</span>
                {result.data.interpretation.length ? (
                  result.data.interpretation.map((chip) => (
                    <Chip key={chip} tone="accent">
                      {chip}
                    </Chip>
                  ))
                ) : (
                  <span className="text-sm text-faint">no specific filters, so matched on meaning</span>
                )}
              </div>
              {result.data.relaxed.length > 0 && (
                <p className="text-sm text-accent">
                  Few exact matches, so these limits were loosened: {result.data.relaxed.join(", ")}.
                </p>
              )}
              {result.data.unresolved_reference && (
                <p className="text-sm text-accent">
                  &ldquo;{result.data.unresolved_reference}&rdquo; is not in your catalogue. Search for it
                  first to use it as a reference.
                </p>
              )}
              <p className="text-xs text-faint">Method: {result.data.method}.</p>
            </div>
            {result.data.items.length ? (
              <TitleGrid items={result.data.items} />
            ) : (
              <EmptyState title="Nothing fits that description" description="Try fewer constraints, or import more titles." />
            )}
          </>
        )}
      </div>
    </div>
  );
}

function ModesTab() {
  const [params, setParams] = useSearchParams();
  const mode = params.get("mode") ?? "tonight";
  const decade = params.get("decade") ?? "2010";
  const result = useQuery({
    queryKey: ["discover", "mode", mode, decade],
    queryFn: () =>
      api.get<{ title: string; note: string; items: TitleCard[] }>(
        `/search/modes/${mode}`,
        mode === "decade" ? { decade } : undefined,
      ),
  });
  return (
    <div>
      <div className="mb-5 flex flex-wrap gap-2">
        {MODES.map(([value, label]) => (
          <Chip key={value} className="py-1.5 text-sm" active={mode === value} onClick={() => setParams({ tab: "modes", mode: value })}>
            {label}
          </Chip>
        ))}
        {mode === "decade" && (
          <Select
            aria-label="Decade"
            className="w-32"
            value={decade}
            onChange={(e) => setParams({ tab: "modes", mode, decade: e.target.value })}
            options={[1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020].map((d) => ({ value: String(d), label: `${d}s` }))}
          />
        )}
      </div>
      {result.isPending && <GridSkeleton count={6} />}
      {result.isError && <ErrorState error={result.error} retry={() => result.refetch()} />}
      {result.data && (
        <>
          <h2 className="mb-1 text-xl font-semibold">{result.data.title}</h2>
          {result.data.note && <p className="mb-3 text-sm text-faint">{result.data.note}</p>}
          <div className="mt-4">
            {result.data.items.length ? (
              <TitleGrid items={result.data.items} showReason />
            ) : (
              <EmptyState title="Nothing here yet" description={result.data.note || "The catalogue has no titles for this mode."} />
            )}
          </div>
        </>
      )}
    </div>
  );
}

interface Decision {
  picks: { slot: string; label: string; fits: string[]; item: TitleCard }[];
  considered: number;
  note: string;
}

function DecideTab() {
  const options = usePreferenceOptions();
  const [form, setForm] = useState({ minutes: "", genre: "", mood: "", media_type: "", language: "", intensity: "any" });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));
  const decide = useMutation({
    mutationFn: () =>
      api.post<Decision>("/decide", {
        minutes: form.minutes ? Number(form.minutes) : null,
        genres: form.genre ? [form.genre] : [],
        mood: form.mood || null,
        media_type: form.media_type || null,
        language: form.language || null,
        intensity: form.intensity,
      }),
  });
  const choose = (key: keyof typeof form, label: string, list: { value: string; label: string }[], any = "Any") => (
    <Field label={label}>
      {(id) => <Select id={id} options={list} placeholder={key === "intensity" ? undefined : any} value={form[key]} onChange={set(key)} />}
    </Field>
  );

  return (
    <div>
      <Card>
        <form
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
          onSubmit={(e) => {
            e.preventDefault();
            decide.mutate();
          }}
        >
          <Field label="Time available (minutes)" hint="Per episode for series.">
            {(id) => <Input id={id} type="number" min={10} max={1000} placeholder="Any" value={form.minutes} onChange={set("minutes")} />}
          </Field>
          {choose("mood", "Mood", [
            { value: "relaxed", label: "Relaxed" },
            { value: "thrilled", label: "Want a thrill" },
            { value: "thoughtful", label: "Thoughtful" },
            { value: "emotional", label: "Emotional" },
            { value: "curious", label: "Curious, want a puzzle" },
            { value: "dark", label: "Something dark" },
            { value: "funny", label: "Want to laugh" },
            { value: "immersed", label: "Escape to another world" },
          ])}
          {choose("media_type", "Movie or series", [
            { value: "movie", label: "Movie" },
            { value: "tv", label: "TV series" },
          ], "Either")}
          {choose("genre", "Preferred genre", options.data?.genres ?? [])}
          {choose("language", "Language", options.data?.languages ?? [])}
          {choose("intensity", "Content intensity", [
            { value: "any", label: "Any" },
            { value: "light", label: "Light" },
            { value: "moderate", label: "Moderate" },
            { value: "intense", label: "Intense" },
          ])}
          <div className="sm:col-span-2 lg:col-span-3">
            <Button type="submit" variant="primary" loading={decide.isPending}>
              <Moon className="size-4" /> Help me decide
            </Button>
          </div>
        </form>
      </Card>
      <div className="mt-6" aria-live="polite">
        {decide.isError && <ErrorState error={decide.error} retry={() => decide.mutate()} />}
        {decide.data?.note && <EmptyState title="No match" description={decide.data.note} />}
        <ul className="grid gap-4 md:grid-cols-2">
          {decide.data?.picks.map((pick) => (
            <li key={pick.slot} className="flex gap-4 rounded-2xl border border-line bg-surface p-4">
              <Link to={href(pick.item)} className="w-24 shrink-0" tabIndex={-1} aria-hidden>
                <Poster src={pick.item.poster_url} title={pick.item.title} year={pick.item.year} />
              </Link>
              <div className="min-w-0">
                <p className="text-xs font-semibold text-accent">{pick.label}</p>
                <h3 className="mt-0.5 text-lg font-semibold">
                  <Link to={href(pick.item)} className="hover:text-accent">
                    {pick.item.title}
                  </Link>
                </h3>
                <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-faint">
                  <MatchBadge match={pick.item.match} /> {subtitle(pick.item)}
                </p>
                {pick.fits.length > 0 && <p className="mt-2 text-sm text-ink/90">{pick.fits.join(" · ")}</p>}
                {pick.item.explanations[0] && <p className="mt-1.5 text-sm text-muted">{pick.item.explanations[0].text}</p>}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export default function Discover() {
  useDocumentTitle("Discover");
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "ask";
  return (
    <div>
      <PageHeader title="Discover" description="Describe it, pick a mode, search precisely, or let CineMind narrow it to a few choices." />
      <Tabs
        value={tab}
        onChange={(value) => setParams(value === "ask" ? {} : { tab: value })}
        tabs={[
          { value: "ask", label: "Ask" },
          { value: "modes", label: "Modes" },
          { value: "decide", label: "Help me decide" },
          {
            value: "search",
            label: (
              <span className="flex items-center gap-1.5">
                <Search className="size-3.5" /> Search & filter
              </span>
            ),
          },
        ]}
      >
        {tab === "ask" && <AskTab />}
        {tab === "modes" && <ModesTab />}
        {tab === "decide" && <DecideTab />}
        {tab === "search" && (
          <>
            <FilterBar chooseType />
            <SearchResults />
          </>
        )}
      </Tabs>
    </div>
  );
}
