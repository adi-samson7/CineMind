import {
  Check,
  EyeOff,
  Heart,
  Meh,
  Minus,
  Plus,
  Scale,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button } from "@/components/common/Button";
import { Dialog } from "@/components/common/Dialog";
import { Chip, Textarea } from "@/components/common";
import { Menu, type MenuEntry } from "@/components/common/Menu";
import { useTitleActions } from "@/hooks/useTitleActions";
import { compareStore, useCompare } from "@/store/compare";
import { useToast } from "@/components/common/Toast";
import type { Characteristic, MediaType, TitleState } from "@/types/api";

type Detail = "disliked" | "more_like_this" | "less_like_this";

const PROMPTS: Record<Detail, { title: string; description: string; placeholder: string }> = {
  disliked: {
    title: "What did not work?",
    description: "Optional. One comment is treated as a hint, not a rule.",
    placeholder: "For example: the story was too slow",
  },
  more_like_this: {
    title: "Show me more like this",
    description: "Pick the qualities you want more of, or leave them all unselected.",
    placeholder: "Anything specific you enjoyed?",
  },
  less_like_this: {
    title: "Show me less like this",
    description: "Pick what is putting you off, if you know.",
    placeholder: "Why is this not for you?",
  },
};

function FeedbackDialog({
  kind,
  characteristics,
  busy,
  onClose,
  onSave,
}: {
  kind: Detail;
  characteristics: Characteristic[];
  busy: boolean;
  onClose: () => void;
  onSave: (explanation: string, focus: string[]) => void;
}) {
  const [text, setText] = useState("");
  const [focus, setFocus] = useState<string[]>([]);
  const prompt = PROMPTS[kind];
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={prompt.title} description={prompt.description}>
      {characteristics.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          {characteristics.map((c) => (
            <Chip
              key={c.key}
              active={focus.includes(c.key)}
              onClick={() =>
                setFocus((all) =>
                  all.includes(c.key) ? all.filter((k) => k !== c.key) : [...all, c.key],
                )
              }
            >
              {c.label}
            </Chip>
          ))}
        </div>
      )}
      <Textarea
        aria-label="Explanation"
        value={text}
        maxLength={1000}
        placeholder={prompt.placeholder}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Skip
        </Button>
        <Button
          variant="primary"
          loading={busy}
          disabled={!text.trim() && focus.length === 0}
          onClick={() => onSave(text.trim(), focus)}
        >
          Save details
        </Button>
      </div>
    </Dialog>
  );
}

export function useFeedbackEntries(id: number, state: TitleState) {
  const actions = useTitleActions(id);
  const [dialog, setDialog] = useState<{ kind: Detail; characteristics: Characteristic[] } | null>(null);

  const send = (type: string) => {
    const detailed = type === "disliked" || type === "more_like_this" || type === "less_like_this";
    actions.feedback.mutate(
      { type },
      {
        onSuccess: (result) => {
          if (detailed) setDialog({ kind: type as Detail, characteristics: result.characteristics });
        },
      },
    );
  };

  const toggle = (type: string, category: "reaction" | "interest" | "steer") => () =>
    state[category] === type ? actions.clearFeedback.mutate(category) : send(type);

  const entry = (
    label: string,
    icon: ReactNode,
    type: string,
    category: "reaction" | "interest" | "steer",
  ): MenuEntry => ({
    label,
    icon,
    checked: state[category] === type,
    onSelect: toggle(type, category),
  });

  const entries: MenuEntry[] = [
    entry("I loved this", <Heart className="size-4" />, "loved", "reaction"),
    entry("I liked this", <ThumbsUp className="size-4" />, "liked", "reaction"),
    entry("It's okay", <Meh className="size-4" />, "okay", "reaction"),
    entry("I disliked this", <ThumbsDown className="size-4" />, "disliked", "reaction"),
    { label: "sep1", separator: true },
    entry("Show me more like this", <Plus className="size-4" />, "more_like_this", "steer"),
    entry("Show me less like this", <Minus className="size-4" />, "less_like_this", "steer"),
    { label: "sep2", separator: true },
    {
      label: "Already watched",
      icon: <Check className="size-4" />,
      checked: state.status === "watched" || state.status === "completed",
      onSelect: () => actions.feedback.mutate({ type: "already_watched" }),
    },
    entry("Not interested", <X className="size-4" />, "not_interested", "interest"),
    entry("Hide recommendation", <EyeOff className="size-4" />, "hidden", "interest"),
  ];

  const element = dialog && (
    <FeedbackDialog
      kind={dialog.kind}
      characteristics={dialog.characteristics}
      busy={actions.feedback.isPending}
      onClose={() => setDialog(null)}
      onSave={(explanation, focus) =>
        actions.feedback.mutate(
          { type: dialog.kind, explanation, focus },
          { onSuccess: () => setDialog(null) },
        )
      }
    />
  );

  return { entries, element, actions, send, toggle };
}

export function FeedbackMenu({
  id,
  title,
  mediaType,
  state,
  trigger,
}: {
  id: number;
  title: string;
  mediaType: MediaType;
  state: TitleState;
  trigger: ReactNode;
}) {
  const { entries, element } = useFeedbackEntries(id, state);
  const toast = useToast();
  const comparing = useCompare().some((e) => e.id === id);
  return (
    <>
      <Menu
        label={title}
        trigger={trigger}
        entries={[
          ...entries,
          { label: "sep3", separator: true },
          {
            label: comparing ? "Remove from comparison" : "Add to comparison",
            icon: <Scale className="size-4" />,
            onSelect: () => {
              const problem = compareStore.toggle({ id, title, media_type: mediaType });
              if (problem) toast.error(problem);
            },
          },
        ]}
      />
      {element}
    </>
  );
}
