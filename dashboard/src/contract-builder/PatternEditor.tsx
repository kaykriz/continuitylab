// Guided pattern editor for pattern_preservation when/then patterns.
//
// The pattern language (docs/BEHAVIOUR_CONTRACTS.md §3.1, implemented in
// src/continuitylab/contracts/predicates.py):
//   - dict key "$name"  captures each key of the matched dict (cannot mix
//     with literal or "$any" keys at the same level);
//   - dict key "$any"   existential quantifier over the object's values;
//   - dict value "$name" captures the matched value (binding);
//   - dict value "$any" matches any value without capturing;
//   - "$$" escapes a literal "$" string;
//   - lists match element-wise (same length, same order).
//
// Per ADR 0009 the guided editor is assistance, not a full visual pattern
// language: it covers literals, captures, bindings, $any, objects and lists,
// and falls back to a JSON sub-textarea for complex patterns. The strict
// contract validator remains the authority — invalid intermediate states are
// surfaced, never hidden.

import { useId, useState } from "react";
import { isCapture } from "./types";

const MAX_DEPTH = 6;

// -- value/key classification --------------------------------------------------

type ValueType = "literal" | "binding" | "any" | "object" | "array";

function valueType(value: unknown): ValueType {
  if (value === "$any") return "any";
  if (typeof value === "string" && isCapture(value)) return "binding";
  if (Array.isArray(value)) return "array";
  if (value !== null && typeof value === "object") return "object";
  return "literal";
}

type KeyType = "literal" | "capture" | "any";

function keyType(key: string): KeyType {
  if (key === "$any") return "any";
  if (isCapture(key)) return "capture";
  return "literal";
}

function parseLiteral(text: string): unknown {
  const trimmed = text.trim();
  if (trimmed === "") return "";
  try {
    return JSON.parse(trimmed);
  } catch {
    return text;
  }
}

function literalText(value: unknown): string {
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

// -- leaf value editor ----------------------------------------------------------

function ValueEditor({
  value,
  onChange,
  depth,
  label,
}: {
  value: unknown;
  onChange: (value: unknown) => void;
  depth: number;
  label: string;
}) {
  const id = useId();
  const type = valueType(value);
  const canNest = depth < MAX_DEPTH;

  const setType = (next: ValueType) => {
    switch (next) {
      case "literal":
        onChange(typeof value === "string" && !isCapture(value) ? value : "");
        break;
      case "binding":
        onChange("$name");
        break;
      case "any":
        onChange("$any");
        break;
      case "object":
        onChange({});
        break;
      case "array":
        onChange([]);
        break;
    }
  };

  return (
    <div className="pattern-value" role="group" aria-label={`${label} value`}>
      <select
        aria-label={`${label} value kind`}
        value={type}
        onChange={(e) => setType(e.target.value as ValueType)}
      >
        <option value="literal">literal</option>
        <option value="binding">binding ($name)</option>
        <option value="any">$any (match anything)</option>
        {canNest && <option value="object">object…</option>}
        {canNest && <option value="array">array…</option>}
      </select>

      {type === "literal" && (
        <input
          type="text"
          aria-label={`${label} literal value`}
          className="mono"
          value={literalText(value)}
          placeholder='e.g. completed, true, 42'
          onChange={(e) => onChange(parseLiteral(e.target.value))}
        />
      )}
      {type === "literal" && typeof value === "string" && value.startsWith("$") && value !== "$$" && (
        <div className="field-warn" role="status">
          Starts with “$”: the pattern language reads this as a binding reference. Use “$$” for a literal dollar sign.
        </div>
      )}
      {type === "binding" && (
        <input
          type="text"
          aria-label={`${label} binding name`}
          className="mono"
          value={typeof value === "string" ? value : "$name"}
          placeholder="$name"
          onChange={(e) => {
            const text = e.target.value.trim();
            onChange(isCapture(text) ? text : text ? `$${text}` : "$name");
          }}
        />
      )}
      {type === "any" && <span className="muted mono">$any</span>}
      {type === "object" && (
        <ObjectEditor
          value={(value && typeof value === "object" && !Array.isArray(value)
            ? value
            : {}) as Record<string, unknown>}
          onChange={onChange}
          depth={depth + 1}
          label={label}
        />
      )}
      {type === "array" && (
        <ArrayEditor
          value={Array.isArray(value) ? value : []}
          onChange={onChange}
          depth={depth + 1}
          label={label}
        />
      )}
    </div>
  );
}

// -- array editor -----------------------------------------------------------------

function ArrayEditor({
  value,
  onChange,
  depth,
  label,
}: {
  value: unknown[];
  onChange: (value: unknown) => void;
  depth: number;
  label: string;
}) {
  return (
    <div className="pattern-array" role="group" aria-label={`${label} array elements`}>
      <div className="muted field-hint">
        Lists match element-wise (same length, same order).
      </div>
      <ol className="pattern-array-items">
        {value.map((item, index) => (
          <li key={index}>
            <ValueEditor
              value={item}
              depth={depth}
              label={`${label} element ${index + 1}`}
              onChange={(next) => {
                const copy = [...value];
                copy[index] = next;
                onChange(copy);
              }}
            />
            <button
              type="button"
              className="btn small danger"
              aria-label={`Remove ${label} element ${index + 1}`}
              onClick={() => onChange(value.filter((_, i) => i !== index))}
            >
              ✕
            </button>
          </li>
        ))}
      </ol>
      {depth < MAX_DEPTH && (
        <button
          type="button"
          className="btn small"
          onClick={() => onChange([...value, ""])}
        >
          + Add element
        </button>
      )}
    </div>
  );
}

// -- object editor ------------------------------------------------------------------

function ObjectEditor({
  value,
  onChange,
  depth,
  label,
}: {
  value: Record<string, unknown>;
  onChange: (value: unknown) => void;
  depth: number;
  label: string;
}) {
  const entries = Object.entries(value);
  const hasCaptureKey = entries.some(([k]) => keyType(k) === "capture");
  const hasOtherKey = entries.some(([k]) => keyType(k) !== "capture");

  const setEntry = (index: number, nextKey: string, nextValue: unknown) => {
    const result: Record<string, unknown> = {};
    entries.forEach(([key, val], i) => {
      if (i === index) {
        if (nextKey) result[nextKey] = nextValue;
      } else {
        result[key] = val;
      }
    });
    onChange(result);
  };

  const removeEntry = (index: number) => {
    const result: Record<string, unknown> = {};
    entries.forEach(([key, val], i) => {
      if (i !== index) result[key] = val;
    });
    onChange(result);
  };

  const addEntry = () => {
    let name = "key";
    let suffix = 1;
    while (name in value) name = `key${++suffix}`;
    onChange({ ...value, [name]: "" });
  };

  return (
    <div className="pattern-object" role="group" aria-label={`${label} object`}>
      {hasCaptureKey && hasOtherKey && (
        <div className="field-warn" role="status">
          Key-capture patterns must not mix with literal or “$any” keys at the same
          level — the validator will reject this object.
        </div>
      )}
      <ul className="pattern-rows">
        {entries.map(([key, val], index) => {
          const kind = keyType(key);
          return (
            <li key={index} className="pattern-row">
              <div className="pattern-key">
                <select
                  aria-label={`${label} key ${index + 1} kind`}
                  value={kind}
                  onChange={(e) => {
                    const next = e.target.value as KeyType;
                    const base = kind === "capture" ? key.slice(1) : kind === "any" ? "" : key;
                    const nextKey =
                      next === "capture"
                        ? `$${base || "name"}`
                        : next === "any"
                          ? "$any"
                          : base || "key";
                    setEntry(index, nextKey, val);
                  }}
                >
                  <option value="literal">key</option>
                  <option value="capture">capture ($name)</option>
                  <option value="any">$any (exists)</option>
                </select>
                {kind === "literal" && (
                  <input
                    type="text"
                    aria-label={`${label} key ${index + 1} name`}
                    className="mono"
                    value={key}
                    onChange={(e) => setEntry(index, e.target.value, val)}
                  />
                )}
                {kind === "capture" && (
                  <input
                    type="text"
                    aria-label={`${label} key ${index + 1} capture name`}
                    className="mono"
                    value={key.startsWith("$") ? key.slice(1) : key}
                    placeholder="name"
                    onChange={(e) => {
                      const name = e.target.value.trim();
                      setEntry(index, name ? `$${name}` : "$name", val);
                    }}
                  />
                )}
                {kind === "any" && <span className="muted mono">$any</span>}
              </div>
              <ValueEditor
                value={val}
                depth={depth}
                label={`${label} key “${key}”`}
                onChange={(next) => setEntry(index, key, next)}
              />
              <button
                type="button"
                className="btn small danger"
                aria-label={`Remove ${label} key “${key}”`}
                onClick={() => removeEntry(index)}
              >
                ✕
              </button>
            </li>
          );
        })}
      </ul>
      {depth < MAX_DEPTH && (
        <button type="button" className="btn small" onClick={addEntry}>
          + Add key
        </button>
      )}
      {depth >= MAX_DEPTH && (
        <div className="field-hint muted">
          Maximum nesting depth reached — use the JSON view for deeper patterns.
        </div>
      )}
    </div>
  );
}

// -- top-level pattern editor (guided ⇄ JSON) ----------------------------------------

export default function PatternEditor({
  label,
  value,
  onChange,
}: {
  label: string;
  value: unknown;
  onChange: (value: unknown) => void;
}) {
  const [mode, setMode] = useState<"guided" | "json">("guided");
  const [jsonText, setJsonText] = useState(() => JSON.stringify(value ?? {}, null, 2));
  const [jsonError, setJsonError] = useState<string | null>(null);
  const id = useId();

  const switchMode = (next: "guided" | "json") => {
    if (next === "json") {
      setJsonText(JSON.stringify(value ?? {}, null, 2));
      setJsonError(null);
    } else {
      // Leaving the JSON view: only accept it if it parses to an object.
      try {
        const parsed = JSON.parse(jsonText);
        if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
          setJsonError("Pattern root must be a JSON object.");
          return;
        }
        setJsonError(null);
        onChange(parsed);
      } catch (e) {
        setJsonError(e instanceof Error ? e.message : String(e));
        return;
      }
    }
    setMode(next);
  };

  const rootIsObject =
    value !== null && typeof value === "object" && !Array.isArray(value);

  return (
    <fieldset className="pattern-editor" aria-label={`${label} pattern`}>
      <legend>{label} pattern</legend>
      <div className="pattern-mode-toggle" role="group" aria-label={`${label} editor mode`}>
        <button
          type="button"
          className={mode === "guided" ? "btn small primary" : "btn small"}
          aria-pressed={mode === "guided"}
          onClick={() => switchMode("guided")}
        >
          Guided
        </button>
        <button
          type="button"
          className={mode === "json" ? "btn small primary" : "btn small"}
          aria-pressed={mode === "json"}
          onClick={() => switchMode("json")}
        >
          JSON
        </button>
      </div>

      {mode === "guided" ? (
        rootIsObject ? (
          <ObjectEditor
            value={value as Record<string, unknown>}
            onChange={onChange}
            depth={1}
            label={label}
          />
        ) : (
          <div className="field-warn" role="status">
            The {label} pattern must be a JSON object — switch to the JSON view to
            fix it.
          </div>
        )
      ) : (
        <div>
          <label className="muted" htmlFor={`${id}-json`}>
            {label} pattern (JSON)
          </label>
          <textarea
            id={`${id}-json`}
            className="code-input"
            rows={8}
            spellCheck={false}
            value={jsonText}
            aria-invalid={jsonError ? true : undefined}
            aria-describedby={jsonError ? `${id}-json-error` : undefined}
            onChange={(e) => {
              setJsonText(e.target.value);
              try {
                const parsed = JSON.parse(e.target.value);
                if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
                  setJsonError("Pattern root must be a JSON object.");
                  return;
                }
                setJsonError(null);
                onChange(parsed);
              } catch (err) {
                // Invalid intermediate state: surfaced, not hidden.
                setJsonError(err instanceof Error ? err.message : String(err));
              }
            }}
          />
          {jsonError && (
            <div className="field-error" id={`${id}-json-error`} role="alert">
              {jsonError}
            </div>
          )}
        </div>
      )}
    </fieldset>
  );
}