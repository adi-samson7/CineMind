import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/common/Button";
import { Chip, ErrorState, Skeleton, Switch, Textarea } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { applyState } from "@/hooks/useTitleActions";
import { api } from "@/services/api";
import type { FullTitleState, Review } from "@/types/api";
import { date, safeUrl } from "@/utils/format";
import { SentimentTag } from "./SentimentPanel";

function Editor({ titleId, review }: { titleId: number; review: FullTitleState["review"] }) {
  const [body, setBody] = useState(review?.body ?? "");
  const [isPublic, setPublic] = useState(review?.is_public ?? false);
  const [spoilers, setSpoilers] = useState(review?.contains_spoilers ?? false);
  const client = useQueryClient();
  const toast = useToast();
  const refresh = (state: FullTitleState) => {
    applyState(client, titleId, state);
    client.invalidateQueries({ queryKey: ["reviews", titleId] });
    client.invalidateQueries({ queryKey: ["sentiment", titleId] });
  };
  const save = useMutation({
    mutationFn: () =>
      api.put<{ state: FullTitleState }>(`/reviews/${titleId}`, {
        body,
        is_public: isPublic,
        contains_spoilers: spoilers,
      }),
    onSuccess: ({ state }) => {
      refresh(state);
      toast.success("Review saved.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const remove = useMutation({
    mutationFn: () => api.delete<FullTitleState>(`/reviews/${titleId}`),
    onSuccess: (state) => {
      refresh(state);
      setBody("");
      toast.success("Review deleted.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  return (
    <div className="rounded-2xl border border-line bg-surface p-4">
      <label htmlFor="review" className="mb-2 block text-sm font-medium">
        Your review
      </label>
      <Textarea
        id="review"
        value={body}
        maxLength={8000}
        placeholder="What worked and what did not? This also helps CineMind learn your taste."
        onChange={(e) => setBody(e.target.value)}
      />
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-5">
          <Switch label="Visible to other users" checked={isPublic} onChange={setPublic} />
          <Switch label="Contains spoilers" checked={spoilers} onChange={setSpoilers} />
        </div>
        <div className="flex gap-2">
          {review && (
            <Button variant="ghost" size="sm" loading={remove.isPending} onClick={() => remove.mutate()}>
              Delete
            </Button>
          )}
          <Button variant="primary" size="sm" disabled={body.trim().length < 3} loading={save.isPending} onClick={() => save.mutate()}>
            Save review
          </Button>
        </div>
      </div>
    </div>
  );
}

function ReviewItem({ review }: { review: Review }) {
  const [revealed, setRevealed] = useState(!review.contains_spoilers || review.is_own);
  const [expanded, setExpanded] = useState(false);
  const long = review.content.length > 500;
  return (
    <li className="rounded-2xl border border-line p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p className="font-medium">{review.is_own ? "You" : review.author}</p>
        <Chip tone={review.source === "cinemind" ? "accent" : undefined}>
          {review.source === "cinemind" ? "Written on CineMind" : `From ${review.source.toUpperCase()}`}
        </Chip>
        {review.is_own && !review.is_public && <Chip>Private</Chip>}
        {review.rating !== null && <span className="text-xs text-muted">{review.rating}/10</span>}
        {review.published_at && <span className="text-xs text-faint">{date(review.published_at)}</span>}
        <span className="ml-auto flex items-center gap-2">
          {review.sentiment?.label ? <SentimentTag label={review.sentiment.label} /> : null}
          {review.sentiment?.uncertain && (
            <span className="text-xs text-faint" title={review.sentiment.reason ?? ""}>
              uncertain
            </span>
          )}
        </span>
      </div>
      {revealed ? (
        <>
          <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-ink/85">
            {long && !expanded ? `${review.content.slice(0, 500)}…` : review.content}
          </p>
          {long && (
            <button type="button" className="mt-1 text-sm text-accent" onClick={() => setExpanded((v) => !v)}>
              {expanded ? "Show less" : "Read all"}
            </button>
          )}
        </>
      ) : (
        <Button size="sm" className="mt-2" onClick={() => setRevealed(true)}>
          Show spoilers
        </Button>
      )}
      {safeUrl(review.url) && (
        <a href={safeUrl(review.url)} target="_blank" rel="noreferrer noopener" className="mt-2 block text-xs text-faint underline">
          Original on {review.source.toUpperCase()}
        </a>
      )}
    </li>
  );
}

export function Reviews({ titleId, own }: { titleId: number; own: FullTitleState["review"] }) {
  const query = useQuery({
    queryKey: ["reviews", titleId],
    queryFn: () => api.get<{ items: Review[] }>(`/titles/${titleId}/reviews`),
  });
  return (
    <div className="space-y-4">
      <Editor key={own?.updated_at ?? "new"} titleId={titleId} review={own} />
      {query.isPending && <Skeleton className="h-24 w-full" />}
      {query.isError && <ErrorState error={query.error} retry={() => query.refetch()} />}
      {query.data && query.data.items.length === 0 && <p className="text-sm text-faint">No reviews yet.</p>}
      <ul className="space-y-3">
        {query.data?.items.map((r) => <ReviewItem key={r.id} review={r} />)}
      </ul>
    </div>
  );
}
