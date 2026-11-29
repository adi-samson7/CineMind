import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Fingerprint, RotateCcw, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { Button } from "@/components/common/Button";
import { Card, Chip, EmptyState, ErrorState, PageHeader, Skeleton } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { AffinityBars, EvolutionChart, StatTile } from "@/components/charts";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { AffinityGroup, Evolution, Taste, TraitPattern } from "@/types/api";
import { count, percent } from "@/utils/format";

function Panel({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <Card>
      <h2 className="font-semibold">{title}</h2>
      {hint && <p className="mt-0.5 text-xs text-faint">{hint}</p>}
      <div className="mt-4">{children}</div>
    </Card>
  );
}

const Group = ({ group, empty }: { group: AffinityGroup; empty?: string }) => (
  <AffinityBars liked={group.liked} disliked={group.disliked} empty={empty} />
);

function Trait({ trait, onVerdict, busy }: { trait: TraitPattern; onVerdict: (v: "confirmed" | "rejected" | null) => void; busy: boolean }) {
  const rejected = trait.status === "rejected";
  return (
    <li className="rounded-xl border border-line p-3.5">
      <div className="flex flex-wrap items-center gap-2">
        {rejected ? (
          <X className="size-4 text-faint" aria-hidden />
        ) : trait.direction === "likes" ? (
          <ThumbsUp className="size-4 text-series-1" aria-hidden />
        ) : (
          <ThumbsDown className="size-4 text-bad" aria-hidden />
        )}
        <h3 className={rejected ? "font-medium text-faint line-through" : "font-medium"}>{trait.label}</h3>
        <Chip>{rejected ? "Marked wrong by you" : trait.direction === "likes" ? "You enjoy this" : "Less your thing"}</Chip>
        <div className="ml-auto flex gap-1">
          {trait.status === "inferred" ? (
            <>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => onVerdict("confirmed")} aria-label={`Confirm ${trait.label}`}>
                <Check className="size-3.5" /> Correct
              </Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => onVerdict("rejected")} aria-label={`${trait.label} is wrong`}>
                <X className="size-3.5" /> Wrong
              </Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onVerdict(null)} aria-label={`Undo correction for ${trait.label}`}>
              <RotateCcw className="size-3.5" /> Undo
            </Button>
          )}
        </div>
      </div>
      {trait.basis.length > 0 && <p className="mt-1.5 text-xs text-muted">Based on {trait.basis.join("; ")}.</p>}
      {(trait.liked_titles.length > 0 || trait.disliked_titles.length > 0) && (
        <p className="mt-1 text-xs text-faint">
          {(trait.direction === "dislikes" ? trait.disliked_titles : trait.liked_titles).join(", ")}
        </p>
      )}
    </li>
  );
}

function Timeline() {
  const [field, setField] = useState<"genres" | "traits">("genres");
  const query = useQuery({ queryKey: ["taste", "evolution"], queryFn: () => api.get<Evolution>("/analytics/evolution") });
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const data = query.data;
  if (!data.periods.length) return <p className="text-sm text-faint">Your timeline starts once you rate or favourite titles.</p>;
  return (
    <div>
      <div className="mb-3 flex gap-2">
        <Chip active={field === "genres"} onClick={() => setField("genres")}>Genres</Chip>
        <Chip active={field === "traits"} onClick={() => setField("traits")}>Story traits</Chip>
      </div>
      <EvolutionChart periods={data.periods} field={field} />
      <p className="mt-3 text-xs text-faint">
        Share of your positive activity per {data.granularity}, from {count(data.periods.reduce((n, p) => n + p.titles, 0), "title")} you
        actually engaged with. Nothing is estimated for periods without activity.
        {data.periods.length < 2 && " More periods appear as you keep using CineMind."}
      </p>
    </div>
  );
}

export default function TasteProfile() {
  useDocumentTitle("Taste profile");
  const client = useQueryClient();
  const toast = useToast();
  const query = useQuery({ queryKey: ["taste"], queryFn: () => api.get<Taste>("/analytics/taste") });
  const verdict = useMutation({
    mutationFn: ({ id, value }: { id: string; value: string | null }) => api.put(`/preferences/traits/${id}`, { verdict: value }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["taste"] });
      client.invalidateQueries({ predicate: (q) => ["home", "recommendations", "title-match"].includes(String(q.queryKey[0])) });
      toast.success("Updated your profile.");
    },
    onError: (error: Error) => toast.error(error.message),
  });

  if (query.isPending) return <div className="space-y-4"><Skeleton className="h-36 w-full" /><Skeleton className="h-96 w-full" /></div>;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const taste = query.data;
  const { stats } = taste;

  if (!taste.signals && !taste.explicit_preferences) {
    return (
      <EmptyState
        icon={<Fingerprint className="size-8" />}
        title="Your taste profile is blank"
        description="Tell us what you like, or rate a few titles. Patterns appear as evidence builds up."
        action={<Button asChild variant="primary"><Link to="/onboarding">Set preferences</Link></Button>}
      />
    );
  }

  const people = [
    ["Actors", taste.actors],
    ["Directors", taste.directors],
    ["Writers", taste.writers],
  ] as const;

  return (
    <div className="space-y-6">
      <PageHeader title="Taste profile" description="What CineMind has learned, the evidence for it, and your chance to correct it." />
      <section aria-label="Your entertainment personality" className="rounded-3xl border border-accent/30 bg-surface p-6 md:p-8">
        <p className="text-xs font-semibold text-accent">Your entertainment personality</p>
        <p className="font-display mt-3 max-w-3xl text-xl leading-relaxed md:text-2xl">{taste.summary}</p>
        <p className="mt-4 text-xs text-faint">
          Learned from {count(taste.signals, "title")} and {count(taste.explicit_preferences, "stated preference")}. Profile maturity {percent(taste.maturity)}.
        </p>
      </section>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Movies watched" value={stats.movies_watched} />
        <StatTile label="Series completed" value={stats.series_completed} />
        <StatTile label="Average rating" value={stats.average_rating === null ? "–" : `${stats.average_rating}/5`} note={count(stats.ratings_count, "rating")} />
        <StatTile label="Most rewatched" value={stats.most_rewatched[0]?.title ?? "–"} note={stats.most_rewatched[0] ? `${stats.most_rewatched[0].times} viewings` : "No rewatches yet"} />
      </div>

      <Panel title="Story and style patterns" hint="Shown only when enough titles or your own statements support them.">
        {taste.traits.length ? (
          <ul className="grid gap-3 lg:grid-cols-2">
            {taste.traits.map((t) => (
              <Trait key={t.id} trait={t} busy={verdict.isPending} onVerdict={(value) => verdict.mutate({ id: t.id, value })} />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-faint">No pattern has enough evidence yet. Rating at least three titles that share a quality usually reveals one.</p>
        )}
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Genres" hint="Blue: you respond well. Red: you tend not to. Values run from &minus;1 to +1."><Group group={taste.genres} /></Panel>
        <Panel title="Languages"><Group group={taste.languages} /></Panel>
        <Panel title="Countries"><Group group={taste.countries} /></Panel>
        <Panel title="Decades"><Group group={taste.decades} /></Panel>
        <Panel title="Length"><Group group={taste.runtime} /></Panel>
        <Panel title="Series format"><Group group={taste.series} /></Panel>
        <Panel title="Content ratings"><Group group={taste.certifications} empty="Needs titles with a content certification." /></Panel>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {people.map(([label, group]) => (
          <Panel key={label} title={label}>
            <Group group={group} empty={`No ${label.toLowerCase()} stand out yet.`} />
          </Panel>
        ))}
      </div>

      <Panel title="Themes" hint="Keywords that recur in what you liked and disliked.">
        <div className="flex flex-wrap gap-2">
          {taste.keywords.liked.map((k) => <Chip key={k.key} tone="good">{k.key}</Chip>)}
          {taste.keywords.disliked.map((k) => <Chip key={k.key} tone="bad"><span className="sr-only">disliked: </span>{k.key}</Chip>)}
          {!taste.keywords.liked.length && !taste.keywords.disliked.length && <span className="text-sm text-faint">No themes yet.</span>}
        </div>
      </Panel>

      <Panel title="How your taste is changing"><Timeline /></Panel>
    </div>
  );
}
