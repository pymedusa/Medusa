import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";

export type ShowChoiceGroup = { title: string; options: { value: string; label: string }[] };
export function useShowCombobox({
  groups,
  value,
  disabled,
  onChange,
}: {
  groups: ShowChoiceGroup[];
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const id = useId();
  const expanded = open && !disabled;
  const options = useMemo(
    () =>
      groups.flatMap((group, groupIndex) =>
        group.options.map((option) => ({ ...option, group: group.title, groupIndex })),
      ),
    [groups],
  );
  const selected = options.find((option) => option.value === value);
  const matches = useMemo(() => {
    const terms = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    return options.filter((option) =>
      terms.every((term) => option.label.toLocaleLowerCase().includes(term)),
    );
  }, [options, query]);
  const visible = matches;
  const activeIndex = Math.min(active, visible.length - 1);
  const renderedGroups = groups.flatMap((group, groupIndex) => {
    const items = visible
      .map((option, index) => ({ ...option, index }))
      .filter((option) => option.groupIndex === groupIndex);
    return items.length ? [{ title: group.title, index: groupIndex, options: items }] : [];
  });
  useEffect(() => {
    if (!expanded) return;
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [expanded]);
  useEffect(() => {
    if (expanded)
      list.current
        ?.querySelector<HTMLElement>(`[data-option-index="${activeIndex}"]`)
        ?.scrollIntoView?.({ block: "nearest" });
  }, [expanded, activeIndex, query]);
  function close(restoreFocus = true) {
    setOpen(false);
    if (restoreFocus) input.current?.focus();
  }
  function openList() {
    if (disabled || expanded) return;
    setOpen(true);
    setQuery("");
    const current = options.findIndex((option) => option.value === value);
    setActive(current >= 0 ? current : 0);
  }
  function choose(next: string) {
    close();
    if (next !== value) onChange(next);
  }
  function keys(event: KeyboardEvent) {
    if (disabled) return;
    if (
      !expanded &&
      !event.ctrlKey &&
      !event.metaKey &&
      !event.altKey &&
      (event.key.length === 1 || event.key === "Backspace" || event.key === "Delete")
    ) {
      event.preventDefault();
      filter(event.key.length === 1 ? event.key : "");
    } else if (event.key === "Escape" && expanded) {
      event.preventDefault();
      event.stopPropagation();
      close();
    } else if (event.key === "Tab" && expanded) {
      close(false);
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      if (!expanded) {
        openList();
        return;
      }
      if (!visible.length) return;
      if (event.key === "Home") setActive(0);
      else if (event.key === "End") setActive(visible.length - 1);
      else
        setActive(
          (activeIndex + (event.key === "ArrowDown" ? 1 : -1) + visible.length) % visible.length,
        );
    } else if (event.key === "Enter" && expanded) {
      event.preventDefault();
      const option = visible[activeIndex];
      if (option) choose(option.value);
    }
  }
  function filter(next: string) {
    setOpen(true);
    setQuery(next);
    setActive(0);
  }
  return {
    root,
    input,
    list,
    id,
    expanded,
    query,
    activeIndex,
    selected,
    matches,
    visible,
    renderedGroups,
    openList,
    close,
    choose,
    keys,
    filter,
    setActive,
  };
}
