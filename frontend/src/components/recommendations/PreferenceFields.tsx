import { useQuery } from "@tanstack/react-query";
import { Ban, Check, Plus, X } from "lucide-react";
import { useState } from "react";
import { Chip, Input } from "@/components/common";
import { Poster } from "@/components/movies/Poster";
import { useDebounce } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { Option, Paged, PreferenceOptions, Preferences, TitleCard } from "@/types/api";
import { cn, subtitle } from "@/utils/format";

export type Draft = Pick<
  Preferences,
  | "content_type"
  | "genres"
  | "languages"
  | "countries"
  | "eras"
  | "runtime_preferences"
  | "series_preferences"
  | "style"
  | "taste_description"
  | "region"
>;

export const emptyDraft: Draft = {
  content_type: "both",
  genres: {},
  languages: [],
  countries: [],
  eras: [],
  runtime_preferences: [],
  series_preferences: [],
  style: {},
  taste_description: "",
  region: "IN",
};

export function usePreferenceOptions() {
  return useQuery({
    queryKey: ["preference-options"],
    queryFn: () => api.get<PreferenceOptions>("/preferences/options"),
    staleTime: Infinity,
  });
}

export function MultiPicker({
  legend,
  hint,
  options,
  value,
  onChange,
  initial,
}: {
  legend: string;
  hint?: string;
  options: Option[];
  value: string[];
  onChange: (value: string[]) => void;
  initial?: number;
}) {
  const [all, setAll] = useState(false);
  const visible =
    initial && !all ? options.filter((o, i) => i < initial || value.includes(o.value)) : options;
  return (
    <fieldset>
      <legend className="mb-1 font-medium">{legend}</legend>
      {hint && <p className="mb-2 text-xs text-faint">{hint}</p>}
      <div className="flex flex-wrap gap-2">
        {visible.map((option) => {
          const selected = value.includes(option.value);
          return (
            <Chip
              key={option.value}
              active={selected}
              onClick={() =>
                onChange(selected ? value.filter((v) => v !== option.value) : [...value, option.value])
              }
              className="py-1.5 text-sm"
            >
              {selected && <Check className="size-3.5" aria-hidden />}
              {option.label}
            </Chip>
          );
        })}
        {initial && options.length > initial && (
          <button type="button" className="px-2 text-sm text-accent" onClick={() => setAll((v) => !v)}>
            {all ? "Show fewer" : `Show all ${options.length}`}
          </button>
        )}
      </div>
    </fieldset>
  );
}

/** Each genre cycles: neutral, like, avoid. */
export function GenrePicker({
  options,
  value,
  onChange,
}: {
  options: Option[];
  value: Record<string, number>;
  onChange: (value: Record<string, number>) => void;
}) {
  return (
    <fieldset>
      <legend className="mb-1 font-medium">Genres</legend>
      <p className="mb-2 text-xs text-faint">Tap once to like, twice to avoid, three times to clear.</p>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => {
          const weight = value[option.value] ?? 0;
          const state = weight > 0 ? "liked" : weight < 0 ? "avoided" : "neutral";
          return (
            <button
              key={option.value}
              type="button"
              aria-label={`${option.label}: ${state}`}
              onClick={() => {
                const next = { ...value };
                if (weight === 0) next[option.value] = 1;
                else if (weight > 0) next[option.value] = -1;
                else delete next[option.value];
                onChange(next);
              }}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm transition-colors",
                state === "liked" && "border-accent/60 bg-accent/15 text-accent",
                state === "avoided" && "border-bad/50 bg-bad/10 text-bad line-through",
                state === "neutral" && "border-line bg-surface-2 text-muted hover:text-ink",
              )}
            >
              {state === "liked" && <Check className="size-3.5" aria-hidden />}
              {state === "avoided" && <Ban className="size-3.5" aria-hidden />}
              {option.label}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

export function StyleQuestions({
  questions,
  value,
  onChange,
}: {
  questions: PreferenceOptions["style_questions"];
  value: Record<string, number>;
  onChange: (value: Record<string, number>) => void;
}) {
  const answers = [
    { score: 1, label: "Yes" },
    { score: 0, label: "No preference" },
    { score: -1, label: "No" },
  ];
  return (
    <div className="space-y-3">
      {questions.map((q) => (
        <fieldset key={q.id} className="flex flex-wrap items-center justify-between gap-2">
          <legend className="float-left text-sm">{q.question}</legend>
          <div className="flex gap-1">
            {answers.map((a) => (
              <Chip
                key={a.score}
                active={(value[q.id] ?? 0) === a.score}
                onClick={() => {
                  const next = { ...value };
                  if (a.score === 0) delete next[q.id];
                  else next[q.id] = a.score;
                  onChange(next);
                }}
              >
                {a.label}
              </Chip>
            ))}
          </div>
        </fieldset>
      ))}
    </div>
  );
}

export function TitlePicker({
  label,
  selected,
  onChange,
  excluded = [],
}: {
  label: string;
  selected: TitleCard[];
  onChange: (titles: TitleCard[]) => void;
  excluded?: number[];
}) {
  const [text, setText] = useState("");
  const query = useDebounce(text.trim(), 250);
  const results = useQuery({
    queryKey: ["picker", query],
    queryFn: () =>
      api.get<Paged>("/search", {
        q: query,
        sort: query ? "relevance" : "popularity",
        page_size: 18,
      }),
  });
  const toggle = (item: TitleCard) =>
    onChange(
      selected.some((s) => s.id === item.id)
        ? selected.filter((s) => s.id !== item.id)
        : [...selected, item],
    );
  const available = (results.data?.items ?? []).filter((i) => !excluded.includes(i.id));

  return (
    <div>
      <Input aria-label={label} placeholder={label} value={text} onChange={(e) => setText(e.target.value)} />
      {selected.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2" aria-label="Selected titles">
          {selected.map((item) => (
            <Chip key={item.id} active onClick={() => toggle(item)}>
              {item.title} <X className="size-3" aria-label="remove" />
            </Chip>
          ))}
        </div>
      )}
      <div className="mt-3 grid grid-cols-3 gap-3 sm:grid-cols-6">
        {available.map((item) => {
          const chosen = selected.some((s) => s.id === item.id);
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={chosen}
              aria-label={`${chosen ? "Deselect" : "Select"} ${item.title}`}
              onClick={() => toggle(item)}
              className="text-left"
            >
              <div className={cn("relative rounded-xl ring-2 ring-transparent transition", chosen && "ring-accent")}>
                <Poster src={item.poster_url} title={item.title} year={item.year} />
                <span
                  className={cn(
                    "absolute right-1.5 top-1.5 flex size-6 items-center justify-center rounded-full",
                    chosen ? "bg-accent text-accent-ink" : "bg-black/70 text-white",
                  )}
                >
                  {chosen ? <Check className="size-3.5" /> : <Plus className="size-3.5" />}
                </span>
              </div>
              <span className="mt-1 block truncate text-xs">{item.title}</span>
              <span className="block truncate text-[11px] text-faint">{subtitle(item)}</span>
            </button>
          );
        })}
      </div>
      {!results.isPending && available.length === 0 && (
        <p className="py-6 text-center text-sm text-faint">No titles found. Try another name.</p>
      )}
    </div>
  );
}
