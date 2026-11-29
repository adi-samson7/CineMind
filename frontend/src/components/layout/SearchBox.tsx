import { useQuery } from "@tanstack/react-query";
import { Search, User } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { Poster } from "@/components/movies/Poster";
import { useDebounce } from "@/hooks/useDebounce";
import { api } from "@/services/api";
import { cn, href } from "@/utils/format";

interface Suggestions {
  titles: { id: number; title: string; media_type: "movie" | "tv"; year: number | null; poster_url: string | null }[];
  people: { id: number; name: string; known_for: string | null }[];
}

export function SearchBox() {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const navigate = useNavigate();
  const box = useRef<HTMLDivElement>(null);
  const listId = useId();
  const query = useDebounce(text.trim(), 200);

  const suggestions = useQuery({
    queryKey: ["suggest", query],
    queryFn: () => api.get<Suggestions>("/search/suggest", { q: query }),
    enabled: query.length >= 2,
    staleTime: 60_000,
  });

  const options =
    query.length >= 2 && suggestions.data
      ? [
          ...suggestions.data.titles.map((t) => ({
            key: `t${t.id}`,
            to: href(t),
            label: t.title,
            meta: `${t.media_type === "tv" ? "Series" : "Movie"}${t.year ? ` · ${t.year}` : ""}`,
            poster: t.poster_url,
            person: false,
          })),
          ...suggestions.data.people.map((p) => ({
            key: `p${p.id}`,
            to: `/person/${p.id}`,
            label: p.name,
            meta: p.known_for ?? "Person",
            poster: null,
            person: true,
          })),
        ]
      : [];

  useEffect(() => setActive(-1), [query]);
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, []);

  const go = (to: string) => {
    setOpen(false);
    setText("");
    navigate(to);
  };

  const onKey = (event: KeyboardEvent) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((i) => (options.length ? (i + step + options.length + 1) % (options.length + 1) : -1));
    } else if (event.key === "Escape") {
      setOpen(false);
    } else if (event.key === "Enter" && text.trim()) {
      event.preventDefault();
      if (open && options[active]) go(options[active].to);
      else go(`/discover?tab=search&q=${encodeURIComponent(text.trim())}`);
    }
  };

  const expanded = open && query.length >= 2;

  return (
    <div ref={box} className="relative w-full max-w-lg">
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" aria-hidden />
      <input
        type="search"
        role="combobox"
        aria-label="Search titles and people"
        aria-expanded={expanded}
        aria-controls={listId}
        aria-activedescendant={expanded && options[active] ? `${listId}-${options[active].key}` : undefined}
        placeholder="Search titles and people"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKey}
        className="h-10 w-full rounded-full border border-line bg-surface-2 pl-9 pr-4 text-sm placeholder:text-faint focus:border-accent/60"
      />
      {expanded && (
        <ul
          id={listId}
          role="listbox"
          className="absolute inset-x-0 top-12 z-40 max-h-[65vh] overflow-y-auto rounded-xl border border-line-strong bg-surface-2 p-1 shadow-2xl"
        >
          {options.map((option, index) => (
            <li key={option.key} id={`${listId}-${option.key}`} role="option" aria-selected={index === active}>
              <button
                type="button"
                tabIndex={-1}
                onClick={() => go(option.to)}
                onMouseEnter={() => setActive(index)}
                className={cn("flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left", index === active && "bg-surface-3")}
              >
                {option.person ? (
                  <span className="flex h-12 w-8 items-center justify-center rounded-md bg-surface-3">
                    <User className="size-4 text-faint" aria-hidden />
                  </span>
                ) : (
                  <Poster src={option.poster} title={option.label} className="w-8 shrink-0 rounded-md [&_span]:hidden" />
                )}
                <span className="min-w-0">
                  <span className="block truncate text-sm">{option.label}</span>
                  <span className="block text-xs text-faint">{option.meta}</span>
                </span>
              </button>
            </li>
          ))}
          <li role="option" aria-selected={false}>
            <button
              type="button"
              tabIndex={-1}
              onClick={() => go(`/discover?tab=search&q=${encodeURIComponent(text.trim())}`)}
              className="w-full rounded-lg px-3 py-2.5 text-left text-sm text-accent hover:bg-surface-3"
            >
              {suggestions.isFetching ? "Searching…" : `See all results for “${text.trim()}”`}
            </button>
          </li>
        </ul>
      )}
    </div>
  );
}
