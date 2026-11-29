import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Chip, ErrorState, Skeleton } from "@/components/common";
import { api } from "@/services/api";
import type { Sentiment, SentimentLabel, Theme } from "@/types/api";
import { count, SENTIMENT } from "@/utils/format";

const LABELS = Object.keys(SENTIMENT) as SentimentLabel[];

export function SentimentTag({ label }: { label: SentimentLabel }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink">
      <span className="size-2.5 rounded-full" style={{ background: SENTIMENT[label].color }} aria-hidden />
      {SENTIMENT[label].label}
    </span>
  );
}

/** One whole split into positive, mixed and negative shares. */
function ShareBar({ data }: { data: Sentiment }) {
  const parts = [
    { name: "Positive", value: data.positive_pct, color: SENTIMENT.very_positive.color },
    { name: "Mixed", value: data.mixed_pct, color: SENTIMENT.mixed.color },
    { name: "Negative", value: data.negative_pct, color: SENTIMENT.very_negative.color },
  ];
  return (
    <figure>
      <div
        role="img"
        aria-label={parts.map((p) => `${p.name} ${p.value}%`).join(", ")}
        className="flex h-7 gap-0.5 overflow-hidden"
      >
        {parts
          .filter((p) => p.value > 0)
          .map((p) => (
            <div
              key={p.name}
              title={`${p.name}: ${p.value}%`}
              className="flex min-w-1 items-center rounded px-2 text-xs font-semibold text-white"
              style={{ width: `${p.value}%`, background: p.color }}
            >
              {p.value >= 12 ? `${Math.round(p.value)}%` : ""}
            </div>
          ))}
      </div>
      <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        {parts.map((p) => (
          <span key={p.name} className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm" style={{ background: p.color }} aria-hidden />
            {p.name} {p.value}%
          </span>
        ))}
      </figcaption>
    </figure>
  );
}

function Aspects({ data }: { data: Sentiment }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!data.aspects.length) {
    return <p className="text-sm text-faint">No review discussed a specific aspect clearly enough.</p>;
  }
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Sentiment by aspect, from negative (left) to positive (right)</caption>
      <thead className="sr-only">
        <tr>
          <th>Aspect</th>
          <th>Score</th>
          <th>Sentiment</th>
        </tr>
      </thead>
      <tbody>
        {data.aspects.map((a) => {
          const width = Math.min(50, Math.abs(a.score) * 50);
          const quote = a.score >= 0 ? (a.best_snippet ?? a.worst_snippet) : (a.worst_snippet ?? a.best_snippet);
          return (
            <tr key={a.aspect} className="border-b border-line last:border-0">
              <th scope="row" className="w-40 py-2.5 pr-3 text-left align-top font-medium">
                <button type="button" className="text-left hover:text-accent" aria-expanded={open === a.aspect} onClick={() => setOpen(open === a.aspect ? null : a.aspect)}>
                  {a.label_name}
                </button>
                <span className="block text-xs font-normal text-faint">{count(a.review_count, "review")}</span>
              </th>
              <td className="py-2.5 align-top">
                <div className="relative mt-1 h-3" title={`${a.label_name}: score ${a.score.toFixed(2)}; ${a.positive_pct}% positive, ${a.negative_pct}% negative`}>
                  <span className="absolute inset-y-[-3px] left-1/2 w-px bg-line-strong" aria-hidden />
                  <span
                    className="absolute inset-y-0"
                    style={{
                      background: SENTIMENT[a.label].color,
                      width: `${Math.max(width, 1)}%`,
                      left: a.score >= 0 ? "50%" : `${50 - Math.max(width, 1)}%`,
                      borderRadius: a.score >= 0 ? "0 4px 4px 0" : "4px 0 0 4px",
                    }}
                    aria-hidden
                  />
                </div>
                <span className="sr-only">{a.score.toFixed(2)}</span>
                {open === a.aspect && quote && (
                  <blockquote className="mt-2 border-l-2 border-line-strong pl-3 text-xs italic text-muted">&ldquo;{quote}&rdquo;</blockquote>
                )}
              </td>
              <td className="w-32 py-2.5 pl-3 text-right align-top">
                <SentimentTag label={a.label} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Themes({ title, themes, tone }: { title: string; themes: Theme[]; tone?: "good" | "bad" }) {
  if (!themes.length) return null;
  return (
    <div>
      <h4 className="mb-2 text-sm font-medium">{title}</h4>
      <div className="flex flex-wrap gap-2">
        {themes.map((t) => (
          <Chip key={t.term} tone={tone}>
            {t.term} <span className="opacity-60">&times;{t.reviews}</span>
          </Chip>
        ))}
      </div>
    </div>
  );
}

export function SentimentPanel({ titleId }: { titleId: number }) {
  const query = useQuery({
    queryKey: ["sentiment", titleId],
    queryFn: () => api.get<Sentiment>(`/titles/${titleId}/sentiment`),
  });
  if (query.isPending) {
    return (
      <div role="status">
        <Skeleton className="h-24 w-full" />
        <p className="mt-2 text-xs text-faint">Analysing reviews. The first run loads the model.</p>
      </div>
    );
  }
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const data = query.data;
  if (data.status !== "ok") {
    return (
      <p className="rounded-xl border border-dashed border-line-strong p-5 text-sm text-muted">
        {data.status === "unavailable"
          ? data.reason
          : "There are no analysable reviews yet. Provider reviews need TMDB in full mode; you can also write a public review below."}
      </p>
    );
  }
  const mean = data.mean_score ?? 0;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <p className="text-3xl font-semibold">{SENTIMENT[data.overall_label!].label}</p>
        <p className="text-sm text-muted">
          from {count(data.analyzed_reviews, "review")} (
          {Object.entries(data.sources)
            .map(([source, n]) => `${n} ${source === "cinemind" ? "CineMind" : source.toUpperCase()}`)
            .join(", ")}
          ) &middot; average score {mean >= 0 ? "+" : ""}
          {mean.toFixed(2)} on a &minus;1 to +1 scale
        </p>
      </div>
      {(data.small_sample || data.uncertain_reviews > 0 || data.excluded_reviews > 0) && (
        <p className="rounded-lg border border-accent/30 bg-accent/10 px-3 py-2 text-xs text-muted">
          {data.small_sample && "Very few reviews, so treat this as indicative only. "}
          {data.uncertain_reviews > 0 && `${count(data.uncertain_reviews, "reading")} marked uncertain. `}
          {data.excluded_reviews > 0 && `${count(data.excluded_reviews, "review")} left out (unsupported language or low confidence).`}
        </p>
      )}
      <ShareBar data={data} />
      <details className="text-xs text-muted">
        <summary>Five-level breakdown</summary>
        <table className="mt-2">
          <tbody>
            {LABELS.map((label) => (
              <tr key={label}>
                <th scope="row" className="py-0.5 pr-6 text-left font-normal">
                  <SentimentTag label={label} />
                </th>
                <td className="tabular-nums">{data.distribution[label]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      <div>
        <h3 className="mb-1 font-semibold">By aspect</h3>
        <p className="mb-2 text-xs text-faint">Bars grow right for praise and left for criticism. Select an aspect to read an example.</p>
        <Aspects data={data} />
      </div>
      <div className="grid gap-5 md:grid-cols-2">
        <div>
          <h4 className="mb-2 text-sm font-medium">Most praised</h4>
          <div className="flex flex-wrap gap-2">
            {data.most_praised.length ? data.most_praised.map((a) => <Chip key={a} tone="good">{a}</Chip>) : <span className="text-xs text-faint">No clear consensus.</span>}
          </div>
        </div>
        <div>
          <h4 className="mb-2 text-sm font-medium">Most criticised</h4>
          <div className="flex flex-wrap gap-2">
            {data.most_criticized.length ? data.most_criticized.map((a) => <Chip key={a} tone="bad">{a}</Chip>) : <span className="text-xs text-faint">No recurring complaint.</span>}
          </div>
        </div>
        <Themes title="Recurring praise" themes={data.praise_themes} tone="good" />
        <Themes title="Recurring complaints" themes={data.complaint_themes} tone="bad" />
        <Themes title="Common discussion themes" themes={data.discussion_themes} />
        {data.emotional_tone.length > 0 && (
          <Themes title="Emotional tone words" themes={data.emotional_tone.map((t) => ({ term: t.tone, reviews: t.reviews }))} />
        )}
      </div>
      {data.expectations.length > 0 && (
        <div>
          <h4 className="mb-2 text-sm font-medium">Audience expectations</h4>
          <ul className="space-y-2 text-sm text-muted">
            {data.expectations.map((e) => (
              <li key={e.text} className="border-l-2 border-line-strong pl-3">
                {e.text}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-faint">
        Automated analysis by {data.model?.name} ({data.model?.backend}), separate from provider star
        ratings.
        {data.model?.metrics?.sst5_test
          ? ` Measured polarity accuracy on public movie-review test data: ${(data.model.metrics.sst5_test.polarity.accuracy * 100).toFixed(1)}%.`
          : ""}
      </p>
    </div>
  );
}
