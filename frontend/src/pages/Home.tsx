import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Bookmark, BookmarkCheck, Info } from "lucide-react";
import { Link } from "react-router";
import { Button } from "@/components/common/Button";
import { EmptyState, ErrorState, Skeleton } from "@/components/common";
import { TitleRow } from "@/components/movies/TitleLists";
import { Poster } from "@/components/movies/Poster";
import { MatchBadge } from "@/components/recommendations/MatchBadge";
import { useAuth } from "@/hooks/useAuth";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { useTitleActions } from "@/hooks/useTitleActions";
import { api } from "@/services/api";
import type { HomeData, TitleCard } from "@/types/api";
import { href, subtitle } from "@/utils/format";

function Hero({ item }: { item: TitleCard }) {
  const actions = useTitleActions(item.id);
  return (
    <motion.section
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      aria-label="Top pick"
      className="relative mb-10 overflow-hidden rounded-3xl border border-line bg-surface"
    >
      {item.backdrop_url && (
        <>
          <img src={item.backdrop_url} alt="" className="absolute inset-0 size-full object-cover" referrerPolicy="no-referrer" />
          <div className="absolute inset-0 bg-gradient-to-r from-bg via-bg/85 to-bg/20" />
        </>
      )}
      <div className="relative flex gap-6 p-6 md:min-h-80 md:p-10">
        <Link to={href(item)} className="hidden w-44 shrink-0 self-center sm:block" tabIndex={-1} aria-hidden>
          <Poster src={item.poster_url} title={item.title} year={item.year} eager />
        </Link>
        <div className="flex max-w-2xl flex-col justify-center">
          <p className="text-xs font-semibold text-accent">Your top pick right now</p>
          <h2 className="mt-2 text-3xl font-semibold md:text-5xl">{item.title}</h2>
          <div className="mt-3 flex flex-wrap items-center gap-3 text-sm text-muted">
            <MatchBadge match={item.match} />
            <span>{subtitle(item)}</span>
            {item.genres.length > 0 && <span>{item.genres.slice(0, 3).join(", ")}</span>}
          </div>
          <p className="mt-4 line-clamp-3 text-sm leading-relaxed text-ink/85">{item.overview}</p>
          {item.explanations.length > 0 && (
            <ul className="mt-4 space-y-1 text-sm text-muted">
              {item.explanations.slice(0, 2).map((e) => (
                <li key={e.text} className="border-l-2 border-accent/60 pl-3">
                  {e.text}
                </li>
              ))}
            </ul>
          )}
          <div className="mt-6 flex flex-wrap gap-3">
            <Button asChild variant="primary" size="lg">
              <Link to={href(item)}>
                <Info className="size-4" /> View details
              </Link>
            </Button>
            <Button size="lg" onClick={() => actions.watchlist.mutate(!item.state.watchlist)}>
              {item.state.watchlist ? <BookmarkCheck className="size-4 text-accent" /> : <Bookmark className="size-4" />}
              {item.state.watchlist ? "On your watchlist" : "Add to watchlist"}
            </Button>
          </div>
        </div>
      </div>
    </motion.section>
  );
}

export default function Home() {
  useDocumentTitle("Home");
  const { user } = useAuth();
  const home = useQuery({ queryKey: ["home"], queryFn: () => api.get<HomeData>("/recommendations/home") });

  if (home.isPending) {
    return (
      <div role="status" aria-label="Preparing your recommendations">
        <Skeleton className="h-80 w-full rounded-3xl" />
        {[0, 1].map((row) => (
          <div key={row} className="mt-8 flex gap-4 overflow-hidden">
            {Array.from({ length: 8 }, (_, i) => (
              <Skeleton key={i} className="aspect-[2/3] w-44 shrink-0 rounded-xl" />
            ))}
          </div>
        ))}
        <p className="mt-4 text-sm text-faint">Preparing your recommendations. The first run can take a little longer.</p>
      </div>
    );
  }
  if (home.isError) return <ErrorState error={home.error} retry={() => home.refetch()} />;
  const data = home.data;

  if (data.catalog_size === 0) {
    return (
      <EmptyState
        title="Your catalogue is empty"
        description="Import titles to get started: run python run.py setup, or ask an administrator to start a catalogue import from Analytics."
        action={
          <Button asChild variant="primary">
            <Link to="/analytics?tab=system">Open system status</Link>
          </Button>
        }
      />
    );
  }

  return (
    <div>
      <h1 className="sr-only">Home, {user?.display_name}</h1>
      {!data.profile.has_evidence && (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-accent/30 bg-accent/10 p-4 text-sm">
          <p>We do not know your taste yet, so these are well-regarded titles. Tell us what you like.</p>
          <Button asChild size="sm" variant="primary">
            <Link to="/onboarding">Set preferences</Link>
          </Button>
        </div>
      )}
      {data.hero && <Hero item={data.hero} />}
      {data.sections.map((section) => (
        <TitleRow
          key={section.id}
          title={section.title}
          subtitle={section.subtitle}
          items={section.items}
          showReason={section.id === "daily" || section.id === "continue"}
        />
      ))}
    </div>
  );
}
