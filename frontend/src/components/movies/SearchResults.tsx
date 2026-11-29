import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CloudDownload } from "lucide-react";
import { Button } from "@/components/common/Button";
import { EmptyState, ErrorState, GridSkeleton, Pagination } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { useAuth } from "@/hooks/useAuth";
import { useDebounce } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { MediaType, Paged, SystemStatus, TitleCard } from "@/types/api";
import { count } from "@/utils/format";
import { useFilters } from "./FilterBar";
import { TitleGrid } from "./TitleLists";

/** Filtered, paginated catalogue results with an on-demand provider search. */
export function SearchResults({ mediaType }: { mediaType?: MediaType }) {
  const { filters, set } = useFilters();
  const debounced = useDebounce(JSON.stringify(filters), 300);
  const params = { ...(JSON.parse(debounced) as Record<string, string>) };
  if (mediaType) params.media_type = mediaType;
  // A provider filter always applies to one country: the chosen one or the user's own.
  const region = useAuth().user?.region;
  if (params.streaming_provider && !params.region && region) params.region = region;
  const toast = useToast();
  const client = useQueryClient();

  const results = useQuery({
    queryKey: ["search", params],
    queryFn: () => api.get<Paged>("/search", params),
    placeholderData: keepPreviousData,
  });
  const remote = useMutation({
    mutationFn: (query: string) =>
      api.post<{ items: TitleCard[]; warnings: string[] }>("/search/remote", {
        query,
        media_type: params.media_type || null,
      }),
    onSuccess: (data) => {
      data.warnings.forEach(toast.error);
      toast.success(
        data.items.length
          ? `Fetched ${count(data.items.length, "title")} from the providers.`
          : "The providers returned nothing new.",
      );
      client.invalidateQueries({ queryKey: ["search"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });

  // An unfiltered empty catalogue is a setup problem, not a search miss.
  const unfiltered = Object.keys(params).every((k) => k === "media_type" || k === "sort");
  const emptyCatalogue = unfiltered && results.data?.total === 0;
  const status = useQuery({
    queryKey: ["analytics", "system"],
    queryFn: () => api.get<SystemStatus>("/system/status"),
    enabled: emptyCatalogue,
  });

  if (results.isPending) return <GridSkeleton />;
  if (results.isError) return <ErrorState error={results.error} retry={() => results.refetch()} />;
  const data = results.data;
  const fetchButton = params.q && params.q.length >= 2 && (
    <Button loading={remote.isPending} onClick={() => remote.mutate(params.q)}>
      <CloudDownload className="size-4" /> Search providers for &ldquo;{params.q}&rdquo;
    </Button>
  );

  if (emptyCatalogue) {
    const kind = params.media_type === "tv" ? "series" : params.media_type ? "movies" : "titles";
    const hasProvider = status.data?.providers.some(
      (p) => p.configured && p.name !== "omdb" && (!params.media_type || p.media_types.includes(params.media_type)),
    );
    return (
      <EmptyState
        title={`No ${kind} in your catalogue yet`}
        description={
          !status.data
            ? "Checking the data providers…"
            : hasProvider
              ? "Import them by running: python run.py script import_metadata"
              : params.media_type === "movie"
                ? "No movie provider is configured. Set WIKIMEDIA_CONTACT in the .env file, or add TMDB credentials after reading docs/DATA_PROVIDERS.md (TMDB restricts machine-learning use). Restart CineMind, then run: python run.py script import_metadata"
                : "No data provider is configured. Check the .env file, then run: python run.py script import_metadata"
        }
      />
    );
  }

  if (!data.items.length) {
    return (
      <EmptyState
        title="No titles match"
        description={
          params.q
            ? "It may not be in your local catalogue yet."
            : "Try removing a filter or widening the years."
        }
        action={fetchButton}
      />
    );
  }
  return (
    <div aria-busy={results.isFetching}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-faint" role="status">
          {count(data.total, "title")}
        </p>
        {fetchButton}
      </div>
      <TitleGrid items={data.items} />
      <Pagination
        page={data.page}
        pages={data.pages}
        onChange={(page) => {
          set("page", String(page));
          window.scrollTo({ top: 0, behavior: "smooth" });
        }}
      />
    </div>
  );
}
