import { Star } from "lucide-react";
import { useState, type KeyboardEvent, type MouseEvent } from "react";
import { cn } from "@/utils/format";

/** Half-star rating control. Click the current value again to clear it. */
export function RatingStars({
  value,
  onChange,
  disabled,
  size = "size-7",
}: {
  value: number | null;
  onChange: (value: number | null) => void;
  disabled?: boolean;
  size?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const shown = hover ?? value ?? 0;

  const pointed = (event: MouseEvent<HTMLButtonElement>, star: number) => {
    const box = event.currentTarget.getBoundingClientRect();
    // Keyboard activation reports no position and selects the whole star.
    const half = event.clientX > 0 && box.width > 0 && event.clientX - box.left < box.width / 2;
    return half ? star - 0.5 : star;
  };

  const onKey = (event: KeyboardEvent) => {
    const current = value ?? 0;
    let next: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") next = Math.min(5, current + 0.5);
    else if (event.key === "ArrowLeft" || event.key === "ArrowDown") next = Math.max(0.5, current - 0.5);
    else if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      if (value !== null) onChange(null);
      return;
    }
    if (next !== null) {
      event.preventDefault();
      onChange(next);
    }
  };

  return (
    <div
      role="group"
      aria-label={value ? `Your rating: ${value} of 5` : "Rate this title"}
      className="flex items-center"
      onMouseLeave={() => setHover(null)}
      onKeyDown={onKey}
    >
      {[1, 2, 3, 4, 5].map((star) => {
        const fill = Math.max(0, Math.min(1, shown - (star - 1)));
        return (
          <button
            key={star}
            type="button"
            disabled={disabled}
            aria-label={`Rate ${star} of 5`}
            className="relative p-0.5 disabled:opacity-50"
            onMouseMove={(e) => setHover(pointed(e, star))}
            onClick={(e) => {
              const next = pointed(e, star);
              onChange(next === value ? null : next);
            }}
          >
            <Star className={cn(size, "text-line-strong")} strokeWidth={1.5} aria-hidden />
            {fill > 0 && (
              <span
                className="pointer-events-none absolute inset-y-0 left-0.5 flex items-center overflow-hidden"
                style={{ width: `calc((100% - 0.25rem) * ${fill})` }}
              >
                <Star className={cn(size, "shrink-0 fill-accent text-accent")} strokeWidth={1.5} aria-hidden />
              </span>
            )}
          </button>
        );
      })}
      <span className="ml-2 min-w-10 text-sm text-muted">{value ? `${value}/5` : ""}</span>
    </div>
  );
}
