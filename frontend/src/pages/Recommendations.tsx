import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useSearchParams } from "react-router";
import { Button } from "@/components/common/Button";
import { EmptyState, ErrorState, GridSkeleton, PageHeader, Tabs } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { TitleGrid, TitleRow } from "@/components/movies/TitleLists";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { Section, TitleCard } from "@/types/api";
import { count, percent } from "@/utils/format";

interface RecData {
  items: TitleCard[];
  model: {
    weights: Record<string, number>;
    maturity: number;
    signals: number;
    collaborative_available: boolean;
    collaborative_reason: string;
  };
}

const SIGNAL_NAMES: Record<string, string> = {
  content: "Content similarity",
  profile: "Your interaction profile",
  semantic: "Story meaning",
  collaborative: "Similar viewers",
  quality: "Popularity and quality",
};

function ModelNote({ model }: { model: RecData["model"] }) {
  return (
    <details className="mb-6 rounded-2xl border border-line bg-surface p-4 text-sm">
      <summary className="font-medium">
        How these are ranked &middot; {count(model.signals, "title")} learned from
      </summary>
      <dl className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
        {Object.entries(model.weights).map(([key, weight]) => (
          <div key={key} className="rounded-xl bg-surface-2 p-3">
            <dt className="text-xs text-faint">{SIGNAL_NAMES[key] ?? key}</dt>
            <dd className="mt-1 text-lg font-semibold">{percent(weight)}</dd>
          </div>
        ))}
      </dl>
      {!model.collaborative_available && (
        <p className="mt-3 text-faint">Similar-viewer signal is off: {model.collaborative_reason}</p>
      )}
      <p className="mt-2 text-faint">
        Profile maturity {percent(model.maturity)}. New profiles lean on quality and popularity; this
        fades as you rate more. The order also balances variety, so match scores do not always run
        from highest to lowest.
      </p>
    </details>
  );
}

function Ranked({ media }: { media?: "movie" | "tv" }) {
  const query = useQuery({
    queryKey: ["recommendations", media ?? "all"],
    queryFn: () => api.get<RecData>("/recommendations", { media_type: media, limit: 36 }),
  });
  if (query.isPending) return <GridSkeleton />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  if (!query.data.items.length) {
    return <EmptyState title="No recommendations left" description="You have seen or rated everything of this type. Import more titles." />;
  }
  return (
    <>
      <ModelNote model={query.data.model} />
      <TitleGrid items={query.data.items} showReason />
    </>
  );
}

function Gems() {
  const query = useQuery({
    queryKey: ["recommendations", "gems"],
    queryFn: () => api.get<{ items: TitleCard[] }>("/recommendations/hidden-gems"),
  });
  if (query.isPending) return <GridSkeleton />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  return query.data.items.length ? (
    <>
      <p className="mb-4 text-sm text-faint">Titles in the less popular half of your catalogue that fit your taste.</p>
      <TitleGrid items={query.data.items} showReason />
    </>
  ) : (
    <EmptyState title="No hidden gems found" description="A larger catalogue gives this section more to work with." />
  );
}

function Sections({ path, field, empty }: { path: string; field: "sections" | "collections"; empty: string }) {
  const query = useQuery({
    queryKey: ["recommendations", path],
    queryFn: () => api.get<Record<string, (Section & { description?: string })[]>>(path),
  });
  if (query.isPending) return <GridSkeleton count={6} />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const sections = query.data[field];
  if (!sections.length) return <EmptyState title="Nothing yet" description={empty} />;
  return (
    <>
      {sections.map((s) => (
        <TitleRow key={s.id} title={s.title} subtitle={s.description ?? s.subtitle} items={s.items} />
      ))}
    </>
  );
}

export default function Recommendations() {
  useDocumentTitle("Recommendations");
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "all";
  const client = useQueryClient();
  const toast = useToast();
  const refresh = useMutation({
    mutationFn: () => api.post("/recommendations/refresh"),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["recommendations"] });
      client.invalidateQueries({ queryKey: ["home"] });
      toast.success("Recommendations updated.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  return (
    <div>
      <PageHeader
        title="Recommendations"
        description="Ranked for you, each with the signals behind it."
        actions={
          <Button loading={refresh.isPending} onClick={() => refresh.mutate()}>
            <RefreshCw className="size-4" /> Recalculate
          </Button>
        }
      />
      <Tabs
        value={tab}
        onChange={(value) => setParams(value === "all" ? {} : { tab: value })}
        tabs={[
          { value: "all", label: "For you" },
          { value: "movie", label: "Movies" },
          { value: "tv", label: "TV series" },
          { value: "gems", label: "Hidden gems" },
          { value: "because", label: "Because you liked" },
          { value: "collections", label: "Collections" },
        ]}
      >
        {tab === "all" && <Ranked />}
        {tab === "movie" && <Ranked key="movie" media="movie" />}
        {tab === "tv" && <Ranked key="tv" media="tv" />}
        {tab === "gems" && <Gems />}
        {tab === "because" && (
          <Sections path="/recommendations/because" field="sections" empty="Rate or favourite titles you enjoyed to build these." />
        )}
        {tab === "collections" && (
          <Sections path="/recommendations/collections" field="collections" empty="Collections appear once the catalogue has enough matching titles." />
        )}
      </Tabs>
    </div>
  );
}
