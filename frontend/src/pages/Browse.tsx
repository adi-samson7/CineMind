/** Movies and TV Shows: provider lists plus the full filterable catalogue. */
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { EmptyState, ErrorState, GridSkeleton, PageHeader, Tabs } from "@/components/common";
import { FilterBar } from "@/components/movies/FilterBar";
import { SearchResults } from "@/components/movies/SearchResults";
import { TitleGrid } from "@/components/movies/TitleLists";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { MediaType, TitleCard } from "@/types/api";

interface ListData {
  title: string;
  note?: string;
  items: TitleCard[];
}

const LISTS: Record<MediaType, [string, string][]> = {
  movie: [
    ["popular", "Popular"],
    ["trending", "Trending"],
    ["now_playing", "Now playing"],
    ["upcoming", "Upcoming"],
    ["top_rated", "Top rated"],
  ],
  tv: [
    ["popular", "Popular"],
    ["trending", "Trending"],
    ["on_the_air", "On the air"],
    ["upcoming", "Upcoming"],
    ["top_rated", "Top rated"],
  ],
};

function ProviderList({ media, name }: { media: MediaType; name: string }) {
  const base = media === "movie" ? "/movies" : "/tv";
  const list = useQuery({
    queryKey: ["recommendations", "list", media, name],
    queryFn: () => api.get<ListData>(`${base}/lists/${name}`),
  });
  if (list.isPending) return <GridSkeleton />;
  if (list.isError) return <ErrorState error={list.error} retry={() => list.refetch()} />;
  return (
    <>
      {list.data.note && <p className="mb-4 text-sm text-faint">{list.data.note}</p>}
      {list.data.items.length ? (
        <TitleGrid items={list.data.items} />
      ) : (
        <EmptyState
          title="Nothing in this list"
          description={list.data.note || "The configured providers have no data for it yet."}
        />
      )}
    </>
  );
}

function Browse({ media }: { media: MediaType }) {
  const title = media === "movie" ? "Movies" : "TV Shows";
  useDocumentTitle(title);
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "all";
  return (
    <div>
      <PageHeader title={title} description={media === "movie" ? "Browse and filter every film in your catalogue." : "Browse and filter every series in your catalogue."} />
      <Tabs
        value={tab}
        onChange={(value) => setParams(value === "all" ? {} : { tab: value })}
        tabs={[{ value: "all", label: "All" }, ...LISTS[media].map(([value, label]) => ({ value, label }))]}
      >
        {tab === "all" ? (
          <>
            <FilterBar mediaType={media} />
            <SearchResults mediaType={media} />
          </>
        ) : (
          <ProviderList media={media} name={tab} />
        )}
      </Tabs>
    </div>
  );
}

export const Movies = () => <Browse key="movie" media="movie" />;
export const TVShows = () => <Browse key="tv" media="tv" />;
