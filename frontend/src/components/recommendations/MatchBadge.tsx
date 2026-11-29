import { cn } from "@/utils/format";

export const MATCH_NOTE =
  "Estimated preference match based on your profile. It is not a probability that you will enjoy it.";

export function MatchBadge({ match, className }: { match: number | null; className?: string }) {
  if (match === null || match === undefined) return null;
  const tone =
    match >= 75
      ? "text-good border-good/40"
      : match >= 50
        ? "text-accent border-accent/40"
        : "text-muted border-line-strong";
  return (
    <span
      title={MATCH_NOTE}
      className={cn(
        "inline-flex items-center rounded-md border bg-black/80 px-1.5 py-0.5 text-[11px] font-semibold",
        tone,
        className,
      )}
    >
      {match}% match
    </span>
  );
}
