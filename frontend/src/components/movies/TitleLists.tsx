import { ChevronLeft, ChevronRight } from "lucide-react";
import { useRef } from "react";
import type { TitleCard as Card } from "@/types/api";
import { TitleCard } from "./TitleCard";

export function TitleGrid({ items, showReason }: { items: Card[]; showReason?: boolean }) {
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-7 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
      {items.map((item) => (
        <TitleCard key={item.id} item={item} showReason={showReason} />
      ))}
    </div>
  );
}

export function TitleRow({
  title,
  subtitle,
  items,
  showReason,
}: {
  title: string;
  subtitle?: string;
  items: Card[];
  showReason?: boolean;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const scroll = (direction: 1 | -1) =>
    scroller.current?.scrollBy({
      left: direction * scroller.current.clientWidth * 0.85,
      behavior: "smooth",
    });
  const arrow =
    "hidden size-8 items-center justify-center rounded-full border border-line text-muted hover:border-line-strong hover:text-ink md:flex";

  return (
    <section aria-label={title} className="mb-9">
      <div className="mb-3 flex items-end justify-between gap-4">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold md:text-xl">{title}</h2>
          {subtitle && <p className="mt-0.5 text-xs text-faint">{subtitle}</p>}
        </div>
        <div className="flex gap-2">
          <button type="button" className={arrow} onClick={() => scroll(-1)} aria-label={`Scroll ${title} left`}>
            <ChevronLeft className="size-4" />
          </button>
          <button type="button" className={arrow} onClick={() => scroll(1)} aria-label={`Scroll ${title} right`}>
            <ChevronRight className="size-4" />
          </button>
        </div>
      </div>
      <div ref={scroller} className="scrollbar-none -mx-1 flex snap-x gap-4 overflow-x-auto px-1 pb-1 pt-1.5">
        {items.map((item) => (
          <div key={item.id} className="w-36 shrink-0 snap-start sm:w-40 lg:w-44">
            <TitleCard item={item} showReason={showReason} />
          </div>
        ))}
      </div>
    </section>
  );
}
