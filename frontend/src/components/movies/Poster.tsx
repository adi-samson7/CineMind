import { useState } from "react";
import { cn } from "@/utils/format";

function hue(text: string): number {
  let value = 0;
  for (const char of text) value = (value * 31 + char.charCodeAt(0)) % 360;
  return value;
}

/** Lazy poster with an honest typographic stand-in when no artwork exists. */
export function Poster({
  src,
  title,
  year,
  className,
  eager,
  kind,
}: {
  src: string | null | undefined;
  title: string;
  year?: number | null;
  className?: string;
  eager?: boolean;
  kind?: string;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const usable = src && failed !== src;
  return (
    <div className={cn("relative aspect-[2/3] overflow-hidden rounded-xl bg-surface-2", className)}>
      {usable ? (
        <img
          src={src}
          alt={`Poster of ${title}`}
          loading={eager ? "eager" : "lazy"}
          decoding="async"
          referrerPolicy="no-referrer"
          onLoad={() => setLoaded(true)}
          onError={() => setFailed(src)}
          className={cn(
            "size-full object-cover transition-opacity duration-300",
            loaded ? "opacity-100" : "opacity-0",
          )}
        />
      ) : (
        <div
          role="img"
          aria-label={`No poster available for ${title}`}
          className="flex size-full flex-col justify-between p-3"
          style={{ background: `hsl(${hue(title)} 24% 17%)` }}
        >
          <span className="h-1 w-8 rounded-full" style={{ background: `hsl(${hue(title)} 55% 62%)` }} />
          <span className="font-display line-clamp-5 text-base font-semibold leading-tight text-ink/90">
            {title}
          </span>
          <span className="text-[11px] text-ink/50">{[year, kind, "No poster"].filter(Boolean).join(" \u00b7 ")}</span>
        </div>
      )}
    </div>
  );
}
