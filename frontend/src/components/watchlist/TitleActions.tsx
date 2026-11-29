import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bookmark,
  BookmarkCheck,
  CalendarPlus,
  Check,
  EyeOff,
  Heart,
  ListPlus,
  MoreHorizontal,
  Plus,
  Scale,
  Share2,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/common/Button";
import { Dialog } from "@/components/common/Dialog";
import { Input, Select, Textarea } from "@/components/common";
import { Menu } from "@/components/common/Menu";
import { useToast } from "@/components/common/Toast";
import { useFeedbackEntries } from "@/components/recommendations/FeedbackMenu";
import { RatingStars } from "@/components/recommendations/RatingStars";
import { api } from "@/services/api";
import { compareStore, useCompare } from "@/store/compare";
import type { CustomList, TitleDetail } from "@/types/api";
import { date, href, STATUS_LABELS, today } from "@/utils/format";

function ListDialog({ titleId, memberOf }: { titleId: number; memberOf: number[] }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const client = useQueryClient();
  const toast = useToast();
  const lists = useQuery({
    queryKey: ["lists"],
    queryFn: () => api.get<{ lists: CustomList[] }>("/lists"),
    enabled: open,
  });
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["lists"] });
    client.invalidateQueries({ queryKey: ["title", titleId] });
  };
  const toggle = useMutation({
    mutationFn: ({ list, value }: { list: number; value: boolean }) =>
      api.put(`/lists/${list}/items/${titleId}`, { value }),
    onSuccess: refresh,
    onError: (error: Error) => toast.error(error.message),
  });
  const create = useMutation({
    mutationFn: async () => {
      const list = await api.post<CustomList>("/lists", { name });
      await api.put(`/lists/${list.id}/items/${titleId}`, { value: true });
    },
    onSuccess: () => {
      setName("");
      refresh();
    },
    onError: (error: Error) => toast.error(error.message),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={setOpen}
      title="Add to a list"
      trigger={
        <Button>
          <ListPlus className="size-4" /> Lists{memberOf.length ? ` (${memberOf.length})` : ""}
        </Button>
      }
    >
      <ul className="mb-4 space-y-1">
        {lists.data?.lists.map((list) => {
          const member = memberOf.includes(list.id);
          return (
            <li key={list.id}>
              <button type="button" role="checkbox" aria-checked={member} onClick={() => toggle.mutate({ list: list.id, value: !member })} className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm hover:bg-surface-2">
                <span>
                  {list.name} <span className="text-faint">({list.count})</span>
                </span>
                {member ? <Check className="size-4 text-accent" /> : <Plus className="size-4 text-faint" />}
              </button>
            </li>
          );
        })}
        {lists.data?.lists.length === 0 && <li className="text-sm text-faint">You have no custom lists yet.</li>}
      </ul>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        <Input aria-label="New list name" placeholder="New list, e.g. Weekend movies" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" variant="primary" disabled={!name.trim()} loading={create.isPending}>
          Create
        </Button>
      </form>
    </Dialog>
  );
}

export function TitleActions({ title }: { title: TitleDetail }) {
  const { state } = title;
  const { entries, element, actions, toggle } = useFeedbackEntries(title.id, state);
  const toast = useToast();
  const client = useQueryClient();
  const [note, setNote] = useState(state.note);
  const [viewed, setViewed] = useState(today());
  const comparing = useCompare().some((e) => e.id === title.id);
  const statuses = title.media_type === "movie"
    ? ["watching", "watched", "on_hold", "dropped", "rewatching"]
    : ["watching", "completed", "on_hold", "dropped", "rewatching"];

  const share = async () => {
    const url = `${window.location.origin}${href(title)}`;
    const text = `${title.title}${title.year ? ` (${title.year})` : ""}`;
    try {
      if (navigator.share) await navigator.share({ title: text, url });
      else {
        await navigator.clipboard.writeText(`${text} — ${url}`);
        toast.success("Link copied to the clipboard.");
      }
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        toast.error("Could not share. Copy the address from your browser instead.");
      }
    }
  };

  const removeViewing = useMutation({
    mutationFn: (id: number) => api.delete(`/history/${id}`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["title", title.id] });
      client.invalidateQueries({ queryKey: ["history"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant={state.watchlist ? "secondary" : "primary"} onClick={() => actions.watchlist.mutate(!state.watchlist)}>
          {state.watchlist ? <BookmarkCheck className="size-4 text-accent" /> : <Bookmark className="size-4" />}
          {state.watchlist ? "On watchlist" : "Add to watchlist"}
        </Button>
        <Select
          aria-label="Viewing status"
          className="w-52"
          placeholder="Set status"
          value={state.status ?? ""}
          options={statuses.map((s) => ({ value: s, label: STATUS_LABELS[s] }))}
          onChange={(e) => actions.status.mutate({ status: e.target.value || null })}
        />
        <Button size="icon" active={state.reaction === "liked" || state.reaction === "loved"} aria-label="Like" onClick={toggle("liked", "reaction")}>
          <ThumbsUp className="size-4" />
        </Button>
        <Button size="icon" active={state.reaction === "disliked"} aria-label="Dislike" onClick={toggle("disliked", "reaction")}>
          <ThumbsDown className="size-4" />
        </Button>
        <Button size="icon" active={state.favorite} aria-label="Favourite" onClick={() => actions.favorite.mutate(!state.favorite)}>
          <Heart className={state.favorite ? "size-4 fill-current" : "size-4"} />
        </Button>
        <Button size="icon" active={state.interest === "hidden"} aria-label="Hide recommendation" onClick={toggle("hidden", "interest")}>
          <EyeOff className="size-4" />
        </Button>
        <ListDialog titleId={title.id} memberOf={state.list_ids} />
        <Button size="icon" aria-label="Share" onClick={share}>
          <Share2 className="size-4" />
        </Button>
        <Button
          size="icon"
          active={comparing}
          aria-label="Compare"
          onClick={() => {
            const problem = compareStore.toggle({ id: title.id, title: title.title, media_type: title.media_type });
            if (problem) toast.error(problem);
          }}
        >
          <Scale className="size-4" />
        </Button>
        <Menu
          label="Feedback"
          entries={entries}
          trigger={
            <Button size="icon" aria-label="More feedback">
              <MoreHorizontal className="size-4" />
            </Button>
          }
        />
      </div>

      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div className="flex items-center gap-3">
          <span className="text-sm text-muted">Your rating</span>
          <RatingStars value={state.rating} disabled={actions.rate.isPending} onChange={(v) => actions.rate.mutate(v)} />
        </div>
        <Dialog
          title="Viewing history"
          description="Logging a second date counts as a rewatch."
          trigger={
            <Button size="sm">
              <CalendarPlus className="size-4" /> Log a viewing{state.viewings.length ? ` (${state.viewings.length})` : ""}
            </Button>
          }
        >
          <div className="flex gap-2">
            <Input type="date" aria-label="Date watched" max={today()} value={viewed} onChange={(e) => setViewed(e.target.value)} />
            <Button variant="primary" disabled={!viewed} loading={actions.logViewing.isPending} onClick={() => actions.logViewing.mutate(viewed)}>
              Add
            </Button>
          </div>
          <ul className="mt-4 divide-y divide-line">
            {state.viewings.map((v) => (
              <li key={v.id} className="flex items-center justify-between py-2 text-sm">
                {date(v.watched_on)}
                <Button variant="ghost" size="icon" aria-label={`Remove viewing on ${date(v.watched_on)}`} onClick={() => removeViewing.mutate(v.id)}>
                  <Trash2 className="size-4" />
                </Button>
              </li>
            ))}
          </ul>
        </Dialog>
      </div>

      <details className="rounded-2xl border border-line bg-surface p-4" open={!!state.note}>
        <summary className="text-sm font-medium">Personal notes (only you can see these)</summary>
        <Textarea aria-label="Personal notes" className="mt-3" maxLength={5000} value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="mt-2 flex justify-end">
          <Button size="sm" disabled={note === state.note} loading={actions.note.isPending} onClick={() => actions.note.mutate(note)}>
            Save note
          </Button>
        </div>
      </details>
      {element}
    </div>
  );
}
