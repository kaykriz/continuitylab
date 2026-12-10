// Structured waiver editor (ADR 0009, issue #2).
//
// Waivers are structured records — approver, approval timestamp, reason
// (justification), optional expiry and optional scope — never free text.
// Client-side checks mirror the strict schema (waiver_id pattern, justification
// ≥ 10 chars, ISO dates, rule_id must exist in the contract); the live
// validation API remains the authority.

import { useId } from "react";
import { RULE_ID_PATTERN, RuleDraft, WaiverDraft } from "./types";

interface WaiverEditorProps {
  waivers: WaiverDraft[];
  rules: RuleDraft[];
  onChange: (waivers: WaiverDraft[]) => void;
  onAdd: () => void;
}

function Field({
  label,
  htmlFor,
  children,
  hint,
  error,
}: {
  label: string;
  htmlFor: string;
  children: React.ReactNode;
  hint?: string;
  error?: string | null;
}) {
  return (
    <div className="form-field">
      <label htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && !error && <div className="field-hint muted">{hint}</div>}
      {error && (
        <div className="field-error" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export default function WaiverEditor({ waivers, rules, onChange, onAdd }: WaiverEditorProps) {
  const id = useId();
  const ruleIds = rules.map((r) => r.rule_id).filter(Boolean);

  const patch = (index: number, updates: Partial<WaiverDraft>) => {
    const copy = waivers.map((w, i) => (i === index ? { ...w, ...updates } : w));
    onChange(copy);
  };

  const remove = (index: number) => {
    onChange(waivers.filter((_, i) => i !== index));
  };

  return (
    <div className="waiver-editor">
      {waivers.length === 0 && (
        <div className="empty muted">
          No waivers. A waiver records an explicit approval of an intentional behaviour
          change for one rule — approver, timestamp and reason are required.
        </div>
      )}

      {waivers.map((waiver, index) => {
        const base = `${id}-w${index}`;
        const idError =
          waiver.waiver_id && !RULE_ID_PATTERN.test(waiver.waiver_id)
            ? "waiver_id must start with a letter/digit and use only letters, digits, dot, dash, underscore (max 64)."
            : null;
        const justificationError =
          waiver.justification.trim().length < 10
            ? `Reason must be at least 10 characters (currently ${waiver.justification.trim().length}).`
            : null;
        const approverError = waiver.approved_by.trim() ? null : "Approver is required.";
        const dateError = /^\d{4}-\d{2}-\d{2}$/.test(waiver.date) ? null : "Approval date must be ISO (YYYY-MM-DD).";
        const expiresError =
          !waiver.expires || /^\d{4}-\d{2}-\d{2}$/.test(waiver.expires)
            ? null
            : "Expiry must be ISO (YYYY-MM-DD) or empty for “never”.";
        const ruleError =
          waiver.rule_id && !ruleIds.includes(waiver.rule_id)
            ? `No rule with id “${waiver.rule_id}” in this contract.`
            : null;

        const scope = waiver.scope || { version_pairs: null, fixture_tags: null };
        const versionPairs = Array.isArray(scope.version_pairs)
          ? (scope.version_pairs as [string, string][])
          : [];
        const fixtureTags = Array.isArray(scope.fixture_tags)
          ? (scope.fixture_tags as string[])
          : [];

        return (
          <fieldset key={index} className="waiver-card" aria-label={`Waiver ${index + 1}`}>
            <legend>
              Waiver {index + 1}
              {waiver.waiver_id ? <span className="mono muted"> — {waiver.waiver_id}</span> : null}
            </legend>

            <div className="form-grid">
              <Field label="Waiver id" htmlFor={`${base}-wid`} error={idError}
                hint="Unique identifier, e.g. w-scan-delayed.">
                <input
                  id={`${base}-wid`}
                  type="text"
                  className="mono"
                  value={waiver.waiver_id}
                  aria-invalid={idError ? true : undefined}
                  onChange={(e) => patch(index, { waiver_id: e.target.value })}
                />
              </Field>

              <Field label="Rule" htmlFor={`${base}-rid`} error={ruleError}
                hint={ruleIds.length ? undefined : "Add a rule to the contract first."}>
                <select
                  id={`${base}-rid`}
                  value={waiver.rule_id}
                  aria-invalid={ruleError ? true : undefined}
                  onChange={(e) => patch(index, { rule_id: e.target.value })}
                >
                  <option value="">— select a rule —</option>
                  {ruleIds.map((rid) => (
                    <option key={rid} value={rid}>{rid}</option>
                  ))}
                  {waiver.rule_id && !ruleIds.includes(waiver.rule_id) && (
                    <option value={waiver.rule_id}>{waiver.rule_id} (missing)</option>
                  )}
                </select>
              </Field>

              <Field label="Approved by (approver)" htmlFor={`${base}-by`} error={approverError}
                hint="Who accepted the behaviour change.">
                <input
                  id={`${base}-by`}
                  type="text"
                  value={waiver.approved_by}
                  aria-invalid={approverError ? true : undefined}
                  placeholder="e.g. lead@outpost.dev"
                  onChange={(e) => patch(index, { approved_by: e.target.value })}
                />
              </Field>

              <Field label="Approval date (timestamp)" htmlFor={`${base}-date`} error={dateError}
                hint="ISO date the waiver was approved.">
                <input
                  id={`${base}-date`}
                  type="date"
                  value={waiver.date}
                  aria-invalid={dateError ? true : undefined}
                  onChange={(e) => patch(index, { date: e.target.value })}
                />
              </Field>

              <Field label="Expires (optional)" htmlFor={`${base}-expires`} error={expiresError}
                hint="Leave empty for “never expires”.">
                <input
                  id={`${base}-expires`}
                  type="date"
                  value={waiver.expires || ""}
                  aria-invalid={expiresError ? true : undefined}
                  onChange={(e) => patch(index, { expires: e.target.value || null })}
                />
              </Field>

              <Field label="Reason (justification)" htmlFor={`${base}-just`} error={justificationError}
                hint="Why the change is intentional (≥ 10 characters). Shown on run detail.">
                <textarea
                  id={`${base}-just`}
                  rows={3}
                  value={waiver.justification}
                  aria-invalid={justificationError ? true : undefined}
                  aria-describedby={`${base}-just-count`}
                  placeholder="e.g. v1.2 intentionally moves the scan ability to the reward track."
                  onChange={(e) => patch(index, { justification: e.target.value })}
                />
                <div className="field-hint muted" id={`${base}-just-count`} aria-live="polite">
                  {waiver.justification.trim().length} / 10 minimum characters
                </div>
              </Field>
            </div>

            <div className="waiver-scope-toggle">
              <label>
                <input
                  type="checkbox"
                  checked={Boolean(waiver._scopeEnabled)}
                  aria-controls={`${base}-scope`}
                  onChange={(e) => {
                    const enabled = e.target.checked;
                    patch(index, {
                      _scopeEnabled: enabled,
                      scope: enabled
                        ? { version_pairs: versionPairs.length ? versionPairs : null, fixture_tags: fixtureTags.length ? fixtureTags : null }
                        : null,
                    });
                  }}
                />
                Limit scope (version pairs / fixture tags)
              </label>
            </div>

            {waiver._scopeEnabled && (
              <div className="waiver-scope" id={`${base}-scope`} role="group" aria-label="Waiver scope">
                <fieldset>
                  <legend>Version pairs (baseline, candidate)</legend>
                  <div className="field-hint muted">
                    Empty = applies to every version pair.
                  </div>
                  <ul className="pattern-rows">
                    {versionPairs.map((pair, pairIndex) => (
                      <li key={pairIndex} className="pattern-row">
                        <input
                          type="text"
                          className="mono"
                          aria-label={`Version pair ${pairIndex + 1} baseline`}
                          placeholder="baseline version"
                          value={pair[0] || ""}
                          onChange={(e) => {
                            const copy = versionPairs.map((p, i) =>
                              i === pairIndex ? [e.target.value, p[1]] : p
                            ) as [string, string][];
                            patch(index, { scope: { ...scope, version_pairs: copy.length ? copy : null } });
                          }}
                        />
                        <input
                          type="text"
                          className="mono"
                          aria-label={`Version pair ${pairIndex + 1} candidate`}
                          placeholder="candidate version"
                          value={pair[1] || ""}
                          onChange={(e) => {
                            const copy = versionPairs.map((p, i) =>
                              i === pairIndex ? [p[0], e.target.value] : p
                            ) as [string, string][];
                            patch(index, { scope: { ...scope, version_pairs: copy.length ? copy : null } });
                          }}
                        />
                        <button
                          type="button"
                          className="btn small danger"
                          aria-label={`Remove version pair ${pairIndex + 1}`}
                          onClick={() =>
                            patch(index, {
                              scope: {
                                ...scope,
                                version_pairs: versionPairs.filter((_, i) => i !== pairIndex).length
                                  ? versionPairs.filter((_, i) => i !== pairIndex)
                                  : null,
                              },
                            })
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
                    onClick={() =>
                      patch(index, {
                        scope: { ...scope, version_pairs: [...versionPairs, ["", ""]] },
                      })
                    }
                  >
                    + Add pair
                  </button>
                </fieldset>

                <fieldset>
                  <legend>Fixture tags</legend>
                  <div className="field-hint muted">
                    Empty = applies to every fixture. Fixture must carry at least one tag.
                  </div>
                  <ul className="pattern-rows">
                    {fixtureTags.map((tag, tagIndex) => (
                      <li key={tagIndex} className="pattern-row">
                        <input
                          type="text"
                          className="mono"
                          aria-label={`Fixture tag ${tagIndex + 1}`}
                          value={tag}
                          onChange={(e) => {
                            const copy = fixtureTags.map((t, i) => (i === tagIndex ? e.target.value : t));
                            patch(index, { scope: { ...scope, fixture_tags: copy.length ? copy : null } });
                          }}
                        />
                        <button
                          type="button"
                          className="btn small danger"
                          aria-label={`Remove fixture tag ${tagIndex + 1}`}
                          onClick={() =>
                            patch(index, {
                              scope: {
                                ...scope,
                                fixture_tags: fixtureTags.filter((_, i) => i !== tagIndex).length
                                  ? fixtureTags.filter((_, i) => i !== tagIndex)
                                  : null,
                              },
                            })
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
                    onClick={() =>
                      patch(index, { scope: { ...scope, fixture_tags: [...fixtureTags, ""] } })
                    }
                  >
                    + Add tag
                  </button>
                </fieldset>
              </div>
            )}

            <button
              type="button"
              className="btn small danger"
              onClick={() => remove(index)}
            >
              Remove waiver
            </button>
          </fieldset>
        );
      })}

      <button type="button" className="btn" onClick={onAdd}>
        + Add waiver
      </button>
    </div>
  );
}