import { Check, ChevronDown } from "lucide-react";
import { useShowCombobox, type ShowChoiceGroup } from "./useShowCombobox";
import "./show-combobox.css";

export function ShowCombobox({
  groups,
  value,
  onChange,
  disabled = false,
  placeholder = "Select show",
}: {
  groups: ShowChoiceGroup[];
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
}) {
  const state = useShowCombobox({ groups, value, disabled, onChange });
  const activeId =
    state.expanded && state.visible[state.activeIndex]
      ? `${state.id}-option-${state.activeIndex}`
      : undefined;
  return (
    <div
      className="show-combobox"
      ref={state.root}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) state.close(false);
      }}
    >
      <input
        ref={state.input}
        type="text"
        className="select-show"
        role="combobox"
        aria-label="Select show"
        aria-haspopup="listbox"
        aria-expanded={state.expanded}
        aria-controls={state.expanded ? state.id : undefined}
        aria-activedescendant={activeId}
        aria-autocomplete="list"
        autoComplete="off"
        placeholder={state.expanded ? (state.selected?.label ?? placeholder) : placeholder}
        value={state.expanded ? state.query : (state.selected?.label ?? "")}
        disabled={disabled}
        onFocus={state.openList}
        onClick={state.openList}
        onChange={(event) => state.filter(event.target.value)}
        onKeyDown={state.keys}
      />
      <ChevronDown className="show-combobox-chevron" size={12} aria-hidden="true" />
      {state.expanded && (
        <div className="show-combobox-popup">
          {/* Custom ARIA listbox rows support grouped matches and selection icons. */}
          {/* oxlint-disable jsx-a11y/prefer-tag-over-role */}
          <div
            ref={state.list}
            id={state.id}
            role="listbox"
            aria-label="Shows"
            className="show-combobox-list"
          >
            {state.renderedGroups.map((group) => (
              <div key={group.index} role="group" aria-label={group.title}>
                {groups.length > 1 && (
                  <div className="show-combobox-group" aria-hidden="true">
                    {group.title}
                  </div>
                )}
                {group.options.map((option) => (
                  <div
                    key={`${group.index}:${option.value}`}
                    id={`${state.id}-option-${option.index}`}
                    role="option"
                    tabIndex={-1}
                    aria-selected={option.value === value}
                    data-option-index={option.index}
                    className={`show-combobox-option${state.activeIndex === option.index ? " is-active" : ""}`}
                    onFocus={() => state.setActive(option.index)}
                    onKeyDown={state.keys}
                    onPointerMove={() => state.setActive(option.index)}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => state.choose(option.value)}
                  >
                    <span>{option.label}</span>
                    {option.value === value && <Check size={14} aria-hidden="true" />}
                  </div>
                ))}
              </div>
            ))}
          </div>
          {/* oxlint-enable jsx-a11y/prefer-tag-over-role */}
          {!state.visible.length && (
            <output className="show-combobox-status">No shows match your search.</output>
          )}
        </div>
      )}
    </div>
  );
}
