import * as Dropdown from "@radix-ui/react-dropdown-menu";
import { Check } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/utils/format";

export interface MenuEntry {
  label: string;
  icon?: ReactNode;
  onSelect?: () => void;
  checked?: boolean;
  separator?: boolean;
  disabled?: boolean;
}

export function Menu({
  trigger,
  entries,
  label,
}: {
  trigger: ReactNode;
  entries: MenuEntry[];
  label?: string;
}) {
  return (
    <Dropdown.Root>
      <Dropdown.Trigger asChild>{trigger}</Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content
          align="end"
          sideOffset={6}
          collisionPadding={8}
          className="z-[60] max-h-[70vh] min-w-52 overflow-y-auto rounded-xl border border-line-strong bg-surface-2 p-1 text-sm shadow-2xl"
        >
          {label && <Dropdown.Label className="px-3 py-1.5 text-xs text-faint">{label}</Dropdown.Label>}
          {entries.map((entry, index) =>
            entry.separator ? (
              <Dropdown.Separator key={`sep-${index}`} className="my-1 h-px bg-line" />
            ) : (
              <Dropdown.Item
                key={entry.label}
                onSelect={entry.onSelect}
                disabled={entry.disabled}
                className={cn(
                  "flex cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 outline-none",
                  "data-[highlighted]:bg-surface-3 data-[disabled]:opacity-50",
                  entry.checked && "text-accent",
                )}
              >
                <span className="flex size-4 items-center justify-center">{entry.icon}</span>
                <span className="flex-1">{entry.label}</span>
                {entry.checked && <Check className="size-4" aria-label="selected" />}
              </Dropdown.Item>
            ),
          )}
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}
