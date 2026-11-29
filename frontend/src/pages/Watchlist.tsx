import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ListPlus, Pencil, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { Button } from "@/components/common/Button";
import { Dialog } from "@/components/common/Dialog";
import { EmptyState, ErrorState, Field, GridSkeleton, Input, PageHeader, Select, Tabs } from "@/components/common";
import { useToast } from "@/components/common/Toast";
import { Poster } from "@/components/movies/Poster";
import { TitleGrid } from "@/components/movies/TitleLists";
import { useDocumentTitle } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import type { CustomList, TitleCard } from "@/types/api";
import { count } from "@/utils/format";

const TABS: [string, string][] = [
  ["want_to_watch", "Want to watch"],
  ["watching", "Watching"],
  ["watched", "Watched"],
  ["completed", "Completed"],
  ["on_hold", "On hold"],
  ["dropped", "Dropped"],
  ["rewatch", "Rewatch"],
  ["favorites", "Favourites"],
];

function ListForm({ list, onDone, trigger }: { list?: CustomList; onDone: (list: CustomList) => void; trigger: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(list?.name ?? "");
  const [description, setDescription] = useState(list?.description ?? "");
  const toast = useToast();
  const save = useMutation({
    mutationFn: () =>
      list
        ? api.put<CustomList>(`/lists/${list.id}`, { name, description })
        : api.post<CustomList>("/lists", { name, description }),
    onSuccess: (saved) => {
      setOpen(false);
      if (!list) {
        setName("");
        setDescription("");
      }
      onDone(saved);
    },
    onError: (error: Error) => toast.error(error.message),
  });
  return (
    <Dialog open={open} onOpenChange={setOpen} title={list ? "Edit list" : "New list"} trigger={trigger}>
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field label="Name">{(id) => <Input id={id} required maxLength={120} placeholder="Weekend movies" value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Description">{(id) => <Input id={id} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        <div className="flex justify-end">
          <Button type="submit" variant="primary" disabled={!name.trim()} loading={save.isPending}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function ListView({ id, onBack }: { id: number; onBack: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const query = useQuery({ queryKey: ["lists", id], queryFn: () => api.get<CustomList>(`/lists/${id}`) });
  const refresh = () => client.invalidateQueries({ queryKey: ["lists"] });
  const remove = useMutation({
    mutationFn: () => api.delete(`/lists/${id}`),
    onSuccess: () => {
      onBack();
      client.removeQueries({ queryKey: ["lists", id] });
      refresh();
      toast.success("List deleted.");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const removeItem = useMutation({
    mutationFn: (title: number) => api.put(`/lists/${id}/items/${title}`, { value: false }),
    onSuccess: refresh,
    onError: (error: Error) => toast.error(error.message),
  });
  if (query.isPending) return <GridSkeleton count={6} />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const list = query.data;
  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="sm" onClick={onBack}>
          <ArrowLeft className="size-4" /> All lists
        </Button>
        <div className="min-w-0 flex-1">
          <h2 className="text-xl font-semibold">{list.name}</h2>
          {list.description && <p className="text-sm text-muted">{list.description}</p>}
        </div>
        <ListForm list={list} onDone={refresh} trigger={<Button size="sm"><Pencil className="size-3.5" /> Edit</Button>} />
        <Dialog title="Delete this list?" description="The titles themselves are not affected." trigger={<Button size="sm" variant="danger"><Trash2 className="size-3.5" /> Delete</Button>}>
          <div className="flex justify-end">
            <Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>
              Delete list
            </Button>
          </div>
        </Dialog>
      </div>
      {list.items?.length ? (
        <>
          <TitleGrid items={list.items} />
          <details className="mt-6 text-sm">
            <summary className="text-muted">Remove titles from this list</summary>
            <ul className="mt-2 divide-y divide-line">
              {list.items.map((item) => (
                <li key={item.id} className="flex items-center justify-between py-2">
                  {item.title}
                  <Button size="sm" variant="ghost" onClick={() => removeItem.mutate(item.id)} aria-label={`Remove ${item.title} from ${list.name}`}>
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          </details>
        </>
      ) : (
        <EmptyState title="This list is empty" description="Open any title and choose Lists to add it here." />
      )}
    </div>
  );
}

function Lists() {
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get("list")) || null;
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["lists"], queryFn: () => api.get<{ lists: CustomList[] }>("/lists") });
  if (selected) return <ListView id={selected} onBack={() => setParams({ tab: "lists" })} />;
  if (query.isPending) return <GridSkeleton count={4} />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  const create = (
    <ListForm
      onDone={(list) => {
        client.invalidateQueries({ queryKey: ["lists"] });
        setParams({ tab: "lists", list: String(list.id) });
      }}
      trigger={<Button variant="primary"><ListPlus className="size-4" /> New list</Button>}
    />
  );
  if (!query.data.lists.length) {
    return <EmptyState title="No custom lists yet" description="Group titles your way: films to watch with friends, Korean dramas, all-time favourites." action={create} />;
  }
  return (
    <div>
      <div className="mb-4">{create}</div>
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {query.data.lists.map((list) => (
          <li key={list.id}>
            <button type="button" onClick={() => setParams({ tab: "lists", list: String(list.id) })} className="w-full rounded-2xl border border-line bg-surface p-4 text-left hover:border-line-strong">
              <div className="mb-3 flex h-28 gap-2">
                {list.posters.length ? (
                  list.posters.map((poster, i) => <Poster key={i} src={poster} title={list.name} className="h-full rounded-md [&_span]:hidden" />)
                ) : (
                  <div className="flex w-full items-center justify-center rounded-lg bg-surface-2 text-xs text-faint">Empty</div>
                )}
              </div>
              <p className="font-medium">{list.name}</p>
              <p className="text-xs text-faint">{count(list.count, "title")}</p>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function Watchlist() {
  useDocumentTitle("Watchlist");
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "want_to_watch";
  const type = params.get("type") ?? "";
  const query = useQuery({
    queryKey: ["watchlist", tab, type],
    queryFn: () =>
      api.get<{ counts: Record<string, number>; items: TitleCard[] }>("/watchlist", {
        tab: tab === "lists" ? "want_to_watch" : tab,
        media_type: type,
      }),
  });
  const counts = query.data?.counts;
  return (
    <div>
      <PageHeader
        title="Watchlist"
        description="Everything you plan to watch, are watching, or have finished."
        actions={
          tab !== "lists" && (
            <Select
              aria-label="Type"
              className="w-36"
              value={type}
              placeholder="All types"
              options={[{ value: "movie", label: "Movies" }, { value: "tv", label: "TV series" }]}
              onChange={(e) => setParams({ tab, ...(e.target.value ? { type: e.target.value } : {}) })}
            />
          )
        }
      />
      <Tabs
        value={tab}
        onChange={(value) => setParams({ tab: value, ...(type ? { type } : {}) })}
        tabs={[
          ...TABS.map(([value, label]) => ({
            value,
            label: (
              <>
                {label}
                {counts && <span className="ml-1.5 text-xs text-faint">{counts[value]}</span>}
              </>
            ),
          })),
          { value: "lists", label: "My lists" },
        ]}
      >
        {tab === "lists" ? (
          <Lists />
        ) : query.isPending ? (
          <GridSkeleton count={6} />
        ) : query.isError ? (
          <ErrorState error={query.error} retry={() => query.refetch()} />
        ) : query.data.items.length ? (
          <TitleGrid items={query.data.items} />
        ) : (
          <EmptyState
            title="Nothing here yet"
            description="Use the bookmark on any title, or set its viewing status."
            action={<Button asChild variant="primary"><Link to="/discover">Find something to watch</Link></Button>}
          />
        )}
      </Tabs>
    </div>
  );
}
