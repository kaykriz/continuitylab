// Per-rule-kind forms for the four closed contract rule kinds (ADR 0009).
// Typed fields with client-side hints; the live-validation API (the strict
// cl-contract/1 schema) remains the authority on validity.

import { ProfilePathCandidate } from "../api";
import PathInput from "./PathInput";
import PatternEditor from "./PatternEditor";
import {
  ALL_OPS,
  COMPARE_OPS,
  PRESENCE_OPS,
  RULE_KINDS,
  SEVERITIES,
  SET_OPS,
  PATTERN_TEMPLATES,
  RuleDraft,
} from "./types";

interface RuleFormProps {
  rule: RuleDraft;
  onChange: (patch: Partial<RuleDraft>) => void;
  paths: ProfilePathCandidate[];
}

function CommonFields({
  rule,
  onChange,
}: {
  rule: RuleDraft;
  onChange: (patch: Partial<RuleDraft>) => void;
}) {
  return (
    <>
      <div className="form-grid">
        <label>
          Rule id
          <input
            type="text"
            className="mono"
            value={rule.rule_id}
            aria-describedby="rule-id-hint"
            onChange={(e) => onChange({ rule_id: e.target.value })}
          />
        </label>
        <label>
          Severity
          <select
            value={rule.severity || "regression"}
            onChange={(e) => onChange({ severity: e.target.value })}
          >
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </label>
        <label className="wide">
          Description
          <input
            type="text"
            value={rule.description || ""}
            onChange={(e) => onChange({ description: e.target.value })}
          />
        </label>
        <label className="wide">
          Rationale (why this rule exists)
          <textarea
            rows={2}
            value={rule.rationale || ""}
            onChange={(e) => onChange({ rationale: e.target.value })}
          />
        </label>
      </div>
      <div className="field-hint muted" id="rule-id-hint">
        Unique within the contract: letters, digits, dot, dash, underscore; max 64 chars.
      </div>
    </>
  );
}

function PatternPreservationFields({
  rule,
  onChange,
}: {
  rule: RuleDraft;
  onChange: (patch: Partial<RuleDraft>) => void;
}) {
  const applyTemplate = (index: number) => {
    const template = PATTERN_TEMPLATES[index];
    if (!template || template.when === null) return;
    onChange({ when: template.when, then: template.then });
  };

  return (
    <div className="rule-kind-fields">
      <label>
        Template (sets both sides — preservation semantics)
        <select
          defaultValue={0}
          onChange={(e) => applyTemplate(Number(e.target.value))}
        >
          {PATTERN_TEMPLATES.map((t, i) => (
            <option key={t.label} value={i}>{t.label}</option>
          ))}
        </select>
      </label>
      <div className="field-hint muted">
        Capture keys (<code className="mono">$name</code>) bind baseline matches; the
        same binding must satisfy the <code className="mono">then</code> pattern on the
        candidate. Complex patterns: use each side’s JSON view.
      </div>
      <PatternEditor
        label="when (baseline)"
        value={rule.when}
        onChange={(next) => onChange({ when: next })}
      />
      <PatternEditor
        label="then (candidate)"
        value={rule.then}
        onChange={(next) => onChange({ then: next })}
      />
    </div>
  );
}

function ValueCompareFields({
  rule,
  onChange,
  paths,
}: {
  rule: RuleDraft;
  onChange: (patch: Partial<RuleDraft>) => void;
  paths: ProfilePathCandidate[];
}) {
  const form = (rule._form as string) || "cross";
  const op = (rule.op as string) || "eq";
  const isPresence = PRESENCE_OPS.includes(op as (typeof PRESENCE_OPS)[number]);
  const isComparison = COMPARE_OPS.includes(op as (typeof COMPARE_OPS)[number]);

  return (
    <div className="rule-kind-fields">
      <div className="form-grid">
        <label>
          Form
          <select
            value={form}
            onChange={(e) => {
              const next = e.target.value;
              // The two forms are mutually exclusive in the schema: clear the
              // other form's fields when switching.
              if (next === "cross") {
                onChange({
                  _form: "cross",
                  side: null,
                  path: null,
                  value: null,
                  baseline_path: rule.baseline_path || "",
                  candidate_path: rule.candidate_path || "",
                });
              } else {
                onChange({
                  _form: "literal",
                  baseline_path: null,
                  candidate_path: null,
                  side: "baseline",
                  path: "",
                  value: null,
                });
              }
            }}
          >
            <option value="cross">cross (baseline vs candidate)</option>
            <option value="literal">literal (vs a fixed value)</option>
          </select>
        </label>
        <label>
          Operator
          <select value={op} onChange={(e) => onChange({ op: e.target.value })}>
            {ALL_OPS.map((o) => (
              <option key={o} value={o}>{o}</option>
            ))}
          </select>
        </label>
      </div>

      {form === "cross" ? (
        isPresence ? (
          <div className="field-warn" role="status">
            exists/missing operators require the literal form — switch the form above.
          </div>
        ) : (
          <div className="form-grid">
            <PathInput
              label="Baseline path"
              value={(rule.baseline_path as string) || ""}
              onChange={(v) => onChange({ baseline_path: v })}
              candidates={paths}
              allowWildcards={false}
              placeholder="e.g. energy.max"
              hint="Concrete path — wildcards are rejected for value_compare."
            />
            <PathInput
              label="Candidate path"
              value={(rule.candidate_path as string) || ""}
              onChange={(v) => onChange({ candidate_path: v })}
              candidates={paths}
              allowWildcards={false}
              placeholder="e.g. energy.max"
              hint="Concrete path — wildcards are rejected for value_compare."
            />
          </div>
        )
      ) : (
        <div className="form-grid">
          <label>
            Side
            <select
              value={(rule.side as string) || "baseline"}
              onChange={(e) => onChange({ side: e.target.value })}
            >
              <option value="baseline">baseline</option>
              <option value="candidate">candidate</option>
            </select>
          </label>
          <PathInput
            label="Path"
            value={(rule.path as string) || ""}
            onChange={(v) => onChange({ path: v })}
            candidates={paths}
            allowWildcards={false}
            placeholder="e.g. quests.q_reactor.status"
            hint="Concrete path — wildcards are rejected for value_compare."
          />
          {isComparison && (
            <label>
              Value (JSON when possible: numbers, true/false, null; else string)
              <input
                type="text"
                className="mono"
                value={rule.value === null || rule.value === undefined ? "" : JSON.stringify(rule.value)}
                onChange={(e) => {
                  const text = e.target.value.trim();
                  if (text === "") {
                    onChange({ value: null });
                    return;
                  }
                  try {
                    onChange({ value: JSON.parse(text) });
                  } catch {
                    onChange({ value: text });
                  }
                }}
              />
            </label>
          )}
          {isPresence && (
            <div className="field-hint muted">
              exists/missing check the path only — no value is stored.
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function SetCompareFields({
  rule,
  onChange,
  paths,
}: {
  rule: RuleDraft;
  onChange: (patch: Partial<RuleDraft>) => void;
  paths: ProfilePathCandidate[];
}) {
  return (
    <div className="rule-kind-fields">
      <div className="form-grid">
        <label>
          Set operation
          <select
            value={(rule.set_op as string) || "superset"}
            onChange={(e) => onChange({ set_op: e.target.value })}
          >
            {SET_OPS.map((o) => (
              <option key={o} value={o}>{o}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="field-hint muted">
        Both paths must be concrete lists (no <code className="mono">*</code>); elements
        are compared as unordered sets.
      </div>
      <div className="form-grid">
        <PathInput
          label="Baseline path (list)"
          value={(rule.baseline_path as string) || ""}
          onChange={(v) => onChange({ baseline_path: v })}
          candidates={paths}
          allowWildcards={false}
          placeholder="e.g. abilities.unlocked"
        />
        <PathInput
          label="Candidate path (list)"
          value={(rule.candidate_path as string) || ""}
          onChange={(v) => onChange({ candidate_path: v })}
          candidates={paths}
          allowWildcards={false}
          placeholder="e.g. abilities.unlocked"
        />
      </div>
    </div>
  );
}

function NumericDeltaFields({
  rule,
  onChange,
  paths,
}: {
  rule: RuleDraft;
  onChange: (patch: Partial<RuleDraft>) => void;
  paths: ProfilePathCandidate[];
}) {
  const skeletons = Array.isArray(rule.exclude_skeletons)
    ? (rule.exclude_skeletons as string[])
    : [];

  return (
    <div className="rule-kind-fields">
      <div className="form-grid">
        <PathInput
          label="Baseline path"
          value={(rule.baseline_path as string) || ""}
          onChange={(v) => onChange({ baseline_path: v })}
          candidates={paths}
          placeholder="e.g. inventory.items.*.count"
          hint="Wildcards allowed: paired by wildcard skeleton."
        />
        <PathInput
          label="Candidate path"
          value={(rule.candidate_path as string) || ""}
          onChange={(v) => onChange({ candidate_path: v })}
          candidates={paths}
          placeholder="e.g. inventory.items.*.count"
          hint="Wildcards allowed: paired by wildcard skeleton."
        />
        <label>
          Tolerance (candidate − baseline, ≥ 0)
          <input
            type="number"
            min={0}
            step="any"
            value={typeof rule.tolerance === "number" ? rule.tolerance : 0}
            onChange={(e) => {
              const next = Number(e.target.value);
              onChange({ tolerance: Number.isFinite(next) ? Math.max(0, next) : 0 });
            }}
          />
        </label>
      </div>

      <fieldset className="exclude-skeletons" aria-label="Excluded skeletons">
        <legend>Exclude skeletons (optional)</legend>
        <div className="field-hint muted">
          Paths or wildcard skeletons to skip, e.g. <code className="mono">inventory.items.*.equipped</code>.
        </div>
        <ul className="pattern-rows">
          {skeletons.map((skeleton, index) => (
            <li key={index} className="pattern-row">
              <input
                type="text"
                className="mono"
                aria-label={`Excluded skeleton ${index + 1}`}
                value={skeleton}
                onChange={(e) => {
                  const copy = [...skeletons];
                  copy[index] = e.target.value;
                  onChange({ exclude_skeletons: copy });
                }}
              />
              <button
                type="button"
                className="btn small danger"
                aria-label={`Remove excluded skeleton ${index + 1}`}
                onClick={() =>
                  onChange({ exclude_skeletons: skeletons.filter((_, i) => i !== index) })
                }
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
        <button
          type="button"
          className="btn small"
          onClick={() => onChange({ exclude_skeletons: [...skeletons, ""] })}
        >
          + Add skeleton
        </button>
      </fieldset>
    </div>
  );
}

export default function RuleForm({ rule, onChange, paths }: RuleFormProps) {
  const kindInfo = RULE_KINDS.find((k) => k.kind === rule.kind);
  return (
    <div>
      <div className="rule-kind-head">
        <span className="badge blue">{rule.kind}</span>
        {kindInfo && <span className="muted">{kindInfo.blurb}</span>}
      </div>
      <CommonFields rule={rule} onChange={onChange} />
      {rule.kind === "pattern_preservation" && (
        <PatternPreservationFields rule={rule} onChange={onChange} />
      )}
      {rule.kind === "value_compare" && (
        <ValueCompareFields rule={rule} onChange={onChange} paths={paths} />
      )}
      {rule.kind === "set_compare" && (
        <SetCompareFields rule={rule} onChange={onChange} paths={paths} />
      )}
      {rule.kind === "numeric_delta" && (
        <NumericDeltaFields rule={rule} onChange={onChange} paths={paths} />
      )}
    </div>
  );
}