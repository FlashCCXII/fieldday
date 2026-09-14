// src/components/ui/Combobox.jsx
//
// Replaces SearchableInput, which was a fake combobox: <li onClick> with no
// keyboard support, no ARIA roles, and a dropdown that only appeared once you
// had typed - so you could never browse the 30 teams, only guess at names.

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";
import { cn } from "../../utils/cn.js";

// NBA teams expose full_name, NFL teams team_name, NFL players display_name.
// Roster rows from /matchups/{id}/roster are already normalised to `name`.
const optionLabel = (option) =>
  option?.full_name || option?.team_name || option?.display_name || option?.name || "";

// Optional secondary text, right-aligned - used to disambiguate two players
// with the same name by team and position. Set by the caller on the option.
const optionHint = (option) => option?.hint || "";

const MAX_VISIBLE = 50;

export default function Combobox({ label, options = [], value, onSelect, disabled, placeholder }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  const wrapperRef = useRef(null);
  const inputRef = useRef(null);
  const listRef = useRef(null);
  const listId = useId();

  const selectedLabel = optionLabel(value);

  useEffect(() => {
    setQuery(selectedLabel);
  }, [selectedLabel]);

  const filtered = useMemo(() => {
    // An empty query lists everything rather than nothing, so the field is
    // browsable and not just searchable.
    const q = query.trim().toLowerCase();
    const matches = !q || q === selectedLabel.toLowerCase()
      ? options
      : options.filter((o) => optionLabel(o).toLowerCase().includes(q));
    return matches.slice(0, MAX_VISIBLE);
  }, [options, query, selectedLabel]);

  useEffect(() => {
    const onPointerDown = (event) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target)) {
        setOpen(false);
        setQuery(selectedLabel);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [selectedLabel]);

  // Keep the highlighted option scrolled into view during keyboard navigation.
  useEffect(() => {
    if (!open || activeIndex < 0) return;
    listRef.current?.querySelector(`[data-index="${activeIndex}"]`)?.scrollIntoView({ block: "nearest" });
  }, [activeIndex, open]);

  const commit = (option) => {
    onSelect(option);
    setQuery(optionLabel(option));
    setOpen(false);
    setActiveIndex(-1);
    inputRef.current?.focus();
  };

  const handleKeyDown = (event) => {
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) && !open) {
      setOpen(true);
      setActiveIndex(0);
      event.preventDefault();
      return;
    }

    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        setActiveIndex((i) => (i + 1) % Math.max(filtered.length, 1));
        break;
      case "ArrowUp":
        event.preventDefault();
        setActiveIndex((i) => (i <= 0 ? filtered.length - 1 : i - 1));
        break;
      case "Home":
        event.preventDefault();
        setActiveIndex(0);
        break;
      case "End":
        event.preventDefault();
        setActiveIndex(filtered.length - 1);
        break;
      case "Enter":
        if (open && activeIndex >= 0 && filtered[activeIndex]) {
          event.preventDefault();
          commit(filtered[activeIndex]);
        }
        break;
      case "Escape":
        event.preventDefault();
        setOpen(false);
        setQuery(selectedLabel);
        break;
      default:
        break;
    }
  };

  return (
    <div className="relative w-full" ref={wrapperRef}>
      <label
        htmlFor={`${listId}-input`}
        className="mb-1.5 block text-sm font-medium text-muted"
      >
        {label}
      </label>

      <div className="relative">
        <Search
          className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-subtle"
          aria-hidden="true"
        />
        <input
          ref={inputRef}
          id={`${listId}-input`}
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={
            open && activeIndex >= 0 ? `${listId}-option-${activeIndex}` : undefined
          }
          autoComplete="off"
          disabled={disabled}
          value={query}
          placeholder={placeholder || `Search ${label.toLowerCase()}…`}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
            setActiveIndex(0);
            if (e.target.value === "") onSelect(null);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={handleKeyDown}
          className={cn(
            "h-10 w-full rounded-lg border border-line bg-canvas pl-9 pr-9 text-sm text-content",
            "transition-colors placeholder:text-subtle hover:border-line-strong",
            "disabled:cursor-not-allowed disabled:opacity-50"
          )}
        />
        <ChevronDown
          className={cn(
            "pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-subtle transition-transform",
            open && "rotate-180"
          )}
          aria-hidden="true"
        />
      </div>

      {open ? (
        <ul
          ref={listRef}
          id={listId}
          role="listbox"
          aria-label={label}
          className="absolute z-30 mt-1.5 max-h-64 w-full animate-fade-in overflow-y-auto rounded-lg border border-line bg-surface py-1 shadow-xl"
        >
          {filtered.length > 0 ? (
            filtered.map((option, index) => {
              const isSelected = value?.id === option.id;
              return (
                <li
                  key={option.id}
                  id={`${listId}-option-${index}`}
                  data-index={index}
                  role="option"
                  aria-selected={isSelected}
                  onMouseEnter={() => setActiveIndex(index)}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => commit(option)}
                  className={cn(
                    "flex cursor-pointer items-center justify-between px-3 py-2 text-sm",
                    index === activeIndex ? "bg-accent/12 text-content" : "text-muted"
                  )}
                >
                  <span className="truncate">{optionLabel(option)}</span>
                  <span className="flex shrink-0 items-center gap-2 pl-2">
                    {optionHint(option) ? (
                      <span className="text-2xs uppercase text-subtle">{optionHint(option)}</span>
                    ) : null}
                    {isSelected ? (
                      <Check className="h-3.5 w-3.5 text-accent-text" aria-hidden="true" />
                    ) : null}
                  </span>
                </li>
              );
            })
          ) : (
            <li className="px-3 py-2 text-sm text-subtle">No matches</li>
          )}
        </ul>
      ) : null}
    </div>
  );
}
