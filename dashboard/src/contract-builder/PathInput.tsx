// Path autocomplete input following the WAI-ARIA Authoring Practices combobox
// pattern: role="combobox" on the text input, a listbox popup, keyboard
// navigation (Up/Down/Home/End/Enter/Escape), aria-activedescendant tracking
// and aria-describedby hints/errors. No dependencies.

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { ProfilePathCandidate } from "../api";

interface PathInputProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  candidates: ProfilePathCandidate[];
  placeholder?: string;
  hint?: string;
  // Concrete-path fields (value_compare, set_compare) reject '*' — hide
  // wildcard suggestions there so the list only offers usable paths.
  allowWildcards?: boolean;
  error?: string | null;
  disabled?: boolean;
}

const MAX_OPTIONS = 40;

export default function PathInput({
  label,
  value,
  onChange,
  candidates,
  placeholder,
  hint,
  allowWildcards = true,
  error,
  disabled,
}: PathInputProps) {
  const id = useId();
  const listboxId = `${id}-listbox`;
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const wrapRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);

  const options = useMemo(() => {
    const pool = candidates.filter((c) => allowWildcards || !c.path.includes("*"));
    const query = value.trim().toLowerCase();
    const matched = query
      ? pool.filter((c) => c.path.toLowerCase().includes(query))
      : pool;
    // Prefix matches first, then the rest; stable order otherwise.
    const sorted = [...matched].sort((a, b) => {
      const aStarts = query && a.path.toLowerCase().startsWith(query) ? 0 : 1;
      const bStarts = query && b.path.toLowerCase().startsWith(query) ? 0 : 1;
      if (aStarts !== bStarts) return aStarts - bStarts;
      return a.path.localeCompare(b.path);
    });
    return sorted.slice(0, MAX_OPTIONS);
  }, [candidates, value, allowWildcards]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [open]);

  const select = (path: string) => {
    onChange(path);
    setOpen(false);
    setActive(-1);
    inputRef.current?.focus();
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Escape") {
      setOpen(false);
      setActive(-1);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        setActive(event.key === "ArrowDown" ? 0 : options.length - 1);
        return;
      }
      if (options.length === 0) return;
      setActive((current) => {
        if (event.key === "ArrowDown") {
          return current >= options.length - 1 ? 0 : current + 1;
        }
        return current <= 0 ? options.length - 1 : current - 1;
      });
      return;
    }
    if (event.key === "Home" && open && options.length > 0) {
      event.preventDefault();
      setActive(0);
      return;
    }
    if (event.key === "End" && open && options.length > 0) {
      event.preventDefault();
      setActive(options.length - 1);
      return;
    }
    if (event.key === "Enter" && open && active >= 0 && active < options.length) {
      event.preventDefault();
      select(options[active].path);
    }
  };

  const describedBy =
    [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(" ") ||
    undefined;
  const activeId = open && active >= 0 ? `${id}-opt-${active}` : undefined;

  return (
    <div className="path-input" ref={wrapRef}>
      <label htmlFor={id}>{label}</label>
      <div className="path-input-controls">
        <input
          ref={inputRef}
          id={id}
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-controls={listboxId}
          aria-autocomplete="list"
          aria-activedescendant={activeId}
          aria-describedby={describedBy}
          aria-invalid={error ? true : undefined}
          autoComplete="off"
          spellCheck={false}
          className="mono"
          placeholder={placeholder}
          value={value}
          disabled={disabled}
          onChange={(e) => {
            onChange(e.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
        />
        {open && options.length > 0 && (
          <ul
            className="path-suggestions"
            id={listboxId}
            role="listbox"
            aria-label={`${label} suggestions`}
          >
            {options.map((option, index) => (
              <li
                key={`${option.path}-${index}`}
                id={`${id}-opt-${index}`}
                role="option"
                aria-selected={index === active}
                className={index === active ? "active" : undefined}
                // mousedown (not click) so the input keeps focus until we pick.
                onMouseDown={(e) => {
                  e.preventDefault();
                  select(option.path);
                }}
                onMouseEnter={() => setActive(index)}
              >
                <span className="mono suggestion-path">{option.path}</span>
                <span className="badge gray suggestion-source" title={`source: ${option.source}`}>
                  {option.source === "profile" ? "profile" : option.kind === "skeleton" ? "wildcard" : "observed"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {hint && (
        <div className="field-hint muted" id={hintId}>
          {hint}
        </div>
      )}
      {error && (
        <div className="field-error" id={errorId} role="alert">
          {error}
        </div>
      )}
    </div>
  );
}