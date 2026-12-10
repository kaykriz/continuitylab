// Visual behavioural contract builder (ADR 0009, capability 3).
//
// Single source of truth: a `ContractDraft` object. The form view edits it;
// the JSON view is a two-way escape hatch over the same object (parse errors
// are surfaced, never hidden). Live validation debounces POST
// /api/contracts/validate; Save persists via PUT /api/contracts/{id} after a
// valid validation. Path autocomplete candidates come from
// GET /api/profiles/{game_id}/paths (persisted run records only).

import { useEffect, useMemo, useRef, useState } from "react";
import { api, ProfilePathCandidate } from "../api";
import PathInput from "./PathInput";
import RuleForm from "./RuleForms";
import WaiverEditor from "./WaiverEditor";
import {
  ContractDraft,
  RULE_ID_PATTERN,
  RULE_KINDS,
  RuleDraft,
  RuleKind,
  TEMPLATE,
  newRuleDraft,
  newWaiverDraft,
  toContractPayload,
  toDraft,
} from "./types";

type Mode = "form" | "json";

interface ValidationState {
  status: "idle" | "validating" | "valid" | "invalid";
  error?: string;
  ruleCount?: number;
}

interface SaveState {
  status: "idle" | "saving" | "saved" | "error";
  message?: string;
}

export interface LoadedContract {
  data: Record<string, unknown>;
  nonce: number;
}

export default function ContractBuilder({
  onSaved,
  loaded,
}: {
  onSaved: () => void;
  loaded: LoadedContract | null;
}) {
  const [draft, setDraft] = useState<ContractDraft>(() => toDraft(TEMPLATE as unknown as Record<string, unknown>));
  const [mode, setMode] = useState<Mode>("form");
  const [jsonText, setJsonText] = useState(() =>
    JSON.stringify(toContractPayload(toDraft(TEMPLATE as unknown as Record<string, unknown>)), null, 2)
  );
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [validation, setValidation] = useState<ValidationState>({ status: "idle" });
  const [save, setSave] = useState<SaveState>({ status: "idle" });
  const [collapsed, setCollapsed] = useState<Set<number>>(new Set());

  // Path autocomplete source: pick a game, fetch candidates from persisted runs.
  const [gameIds, setGameIds] = useState<string[]>([]);
  const [gameId, setGameId] = useState<string | null>(null);
  const [paths, setPaths] = useState<ProfilePathCandidate[]>([]);
  const [pathsError, setPathsError] = useState<string | null>(null);
  const [pathsNote, setPathsNote] = useState<string | null>(null);
  const [pathsTruncated, setPathsTruncated] = useState(false);

  const debounceRef = useRef<ReturnType<typeof setTimeout>>();
  const validateSeq = useRef(0);

  // -- load a registered contract into the builder -----------------------------

  useEffect(() => {
    if (!loaded) return;
    setDraft(toDraft(loaded.data));
    setMode("form");
    setJsonError(null);
    setSave({ status: "idle" });
    setCollapsed(new Set());
  }, [loaded]);

  // -- game list for the path source -------------------------------------------

  useEffect(() => {
    let alive = true;
    api
      .project()
      .then((info) => {
        if (!alive) return;
        const ids = Array.from(new Set(info.versions.map((v) => v.game_id))).sort();
        setGameIds(ids);
        setGameId((current) => current ?? ids[0] ?? null);
      })
      .catch(() => {
        if (alive) setGameIds([]);
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!gameId) {
      setPaths([]);
      return;
    }
    let alive = true;
    setPathsError(null);
    api
      .profilesPaths(gameId)
      .then((data) => {
        if (!alive) return;
        setPaths(data.paths);
        setPathsTruncated(data.truncated);
        setPathsNote(data.notes.length ? data.notes.join(" ") : null);
      })
      .catch((e) => {
        if (!alive) return;
        setPaths([]);
        setPathsNote(null);
        setPathsError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      alive = false;
    };
  }, [gameId]);

  // -- draft ⇄ JSON two-way sync ------------------------------------------------

  const updateDraft = (next: ContractDraft) => {
    setDraft(next);
    if (mode === "form") {
      // Keep the JSON escape hatch in sync while editing the form.
      setJsonText(JSON.stringify(toContractPayload(next), null, 2));
      setJsonError(null);
    }
  };

  const patchDraft = (patch: Partial<ContractDraft>) => updateDraft({ ...draft, ...patch });

  const onJsonText = (text: string) => {
    setJsonText(text);
    try {
      const parsed = JSON.parse(text);
      if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        setJsonError("Contract root must be a JSON object.");
        return;
      }
      setJsonError(null);
      setDraft(toDraft(parsed as Record<string, unknown>));
    } catch (e) {
      // Invalid intermediate state: surfaced in the JSON pane, never hidden.
      setJsonError(e instanceof Error ? e.message : String(e));
    }
  };

  const switchMode = (next: Mode) => {
    if (next === "form" && jsonError) {
      // Refuse to drop the user's unsaved JSON on the floor: fix the syntax
      // error first (it is displayed in the JSON pane).
      return;
    }
    if (next === "json") {
      setJsonText(JSON.stringify(toContractPayload(draft), null, 2));
      setJsonError(null);
    }
    setMode(next);
  };

  // -- live validation (debounced; the API is the authority) ---------------------

  const validationSource = useMemo<unknown>(() => {
    if (mode === "form") return toContractPayload(draft);
    try {
      return JSON.parse(jsonText);
    } catch {
      return null; // unparseable: surfaced via jsonError, skip API call
    }
  }, [mode, draft, jsonText]);

  useEffect(() => {
    if (mode === "json" && jsonError) {
      setValidation({ status: "invalid", error: jsonError });
      return;
    }
    if (validationSource === null) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    const seq = ++validateSeq.current;
    setValidation((v) => ({ ...v, status: "validating" }));
    debounceRef.current = setTimeout(async () => {
      try {
        const result = await api.validateContract(validationSource);
        if (seq !== validateSeq.current) return;
        setValidation(
          result.valid
            ? {
                status: "valid",
                ruleCount: result.contract?.rules.length,
              }
            : { status: "invalid", error: result.error }
        );
      } catch (e) {
        if (seq !== validateSeq.current) return;
        setValidation({ status: "invalid", error: e instanceof Error ? e.message : String(e) });
      }
    }, 500);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [validationSource, mode, jsonError]);

  // Validate immediately on mount so the first paint has a real result.
  useEffect(() => {
    let cancelled = false;
    api
      .validateContract(toContractPayload(draft))
      .then((result) => {
        if (cancelled) return;
        setValidation(
          result.valid
            ? { status: "valid", ruleCount: result.contract?.rules.length }
            : { status: "invalid", error: result.error }
        );
      })
      .catch(() => {
        /* the debounced validation will retry */
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // -- rules management -----------------------------------------------------------

  const patchRule = (index: number, patch: Partial<RuleDraft>) => {
    const rules = draft.rules.map((r, i) => (i === index ? { ...r, ...patch } : r));
    updateDraft({ ...draft, rules });
  };

  const replaceRule = (index: number, rule: RuleDraft) => {
    const rules = draft.rules.map((r, i) => (i === index ? rule : r));
    updateDraft({ ...draft, rules });
  };

  const addRule = (kind: RuleKind) => {
    updateDraft({ ...draft, rules: [...draft.rules, newRuleDraft(kind)] });
    setCollapsed(new Set());
  };

  const removeRule = (index: number) => {
    updateDraft({ ...draft, rules: draft.rules.filter((_, i) => i !== index) });
    setCollapsed(new Set());
  };

  const toggleCollapsed = (index: number) => {
    setCollapsed((current) => {
      const next = new Set(current);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  // -- waivers ----------------------------------------------------------------------

  const addWaiver = () => {
    const firstRule = draft.rules.find((r) => r.rule_id)?.rule_id || "";
    updateDraft({ ...draft, waivers: [...draft.waivers, newWaiverDraft(firstRule)] });
  };

  // -- save ---------------------------------------------------------------------------

  const contractIdError =
    draft.contract_id && !RULE_ID_PATTERN.test(draft.contract_id)
      ? "Contract id must start with a letter/digit and use only letters, digits, dot, dash, underscore (max 64)."
      : null;
  const canSave =
    validation.status === "valid" &&
    Boolean(draft.contract_id) &&
    !contractIdError &&
    draft.rules.length > 0;

  const doSave = async () => {
    if (!canSave) return;
    setSave({ status: "saving" });
    try {
      const payload = mode === "form" ? toContractPayload(draft) : JSON.parse(jsonText);
      const result = await api.saveContract(draft.contract_id, payload);
      setSave({ status: "saved", message: `Saved to ${result.path}` });
      onSaved();
    } catch (e) {
      setSave({ status: "error", message: e instanceof Error ? e.message : String(e) });
    }
  };

  const startNew = () => {
    setDraft(toDraft(TEMPLATE as unknown as Record<string, unknown>));
    setMode("form");
    setJsonError(null);
    setSave({ status: "idle" });
    setCollapsed(new Set());
  };

  // -- render ---------------------------------------------------------------------------

  return (
    <div className="contract-builder">
      <div className="builder-toolbar">
        <div className="builder-mode" role="tablist" aria-label="Contract editor mode">
          <button
            role="tab"
            aria-selected={mode === "form"}
            aria-controls="builder-form-panel"
            id="builder-tab-form"
            className={mode === "form" ? "btn small primary" : "btn small"}
            onClick={() => switchMode("form")}
            title={mode !== "form" && jsonError ? "Fix the JSON syntax error first" : undefined}
          >
            Form
          </button>
          <button
            role="tab"
            aria-selected={mode === "json"}
            aria-controls="builder-json-panel"
            id="builder-tab-json"
            className={mode === "json" ? "btn small primary" : "btn small"}
            onClick={() => switchMode("json")}
          >
            JSON
          </button>
        </div>

        <label className="builder-game">
          Path suggestions from game
          <select
            value={gameId || ""}
            onChange={(e) => setGameId(e.target.value || null)}
            aria-label="Game used for path autocomplete candidates"
          >
            <option value="">— none —</option>
            {gameIds.map((id) => (
              <option key={id} value={id}>{id}</option>
            ))}
          </select>
        </label>

        <div className="builder-toolbar-actions">
          <button type="button" className="btn small" onClick={startNew}>
            New
          </button>
          <button
            type="button"
            className="btn small primary"
            onClick={doSave}
            disabled={!canSave || save.status === "saving"}
            title={canSave ? "Persist this contract to contracts/" : "Fix validation errors first"}
          >
            {save.status === "saving" ? "Saving…" : "Save"}
          </button>
        </div>
      </div>

      {pathsError && (
        <div className="error-box" role="alert">
          Path suggestions unavailable: {pathsError}
        </div>
      )}
      {!pathsError && gameId && (
        <div className="field-hint muted" aria-live="polite">
          {paths.length} path candidate{paths.length === 1 ? "" : "s"} from persisted runs
          {pathsTruncated ? " (truncated)" : ""}
          {pathsNote ? ` — ${pathsNote}` : ""}
        </div>
      )}

      {save.status === "saved" && (
        <div className="validate-result green" role="status">✓ {save.message}</div>
      )}
      {save.status === "error" && (
        <div className="error-box" role="alert">Save failed: {save.message}</div>
      )}

      <div className="form-grid builder-identity">
        <label>
          Contract id
          <input
            type="text"
            className="mono"
            value={draft.contract_id}
            aria-invalid={contractIdError ? true : undefined}
            aria-describedby="contract-id-hint"
            onChange={(e) => patchDraft({ contract_id: e.target.value })}
          />
        </label>
        <label>
          Title
          <input
            type="text"
            value={draft.title}
            onChange={(e) => patchDraft({ title: e.target.value })}
          />
        </label>
        <label className="wide">
          Description
          <input
            type="text"
            value={draft.description}
            onChange={(e) => patchDraft({ description: e.target.value })}
          />
        </label>
      </div>
      {contractIdError && (
        <div className="field-error" id="contract-id-error" role="alert">
          {contractIdError}
        </div>
      )}
      <div className="field-hint muted" id="contract-id-hint">
        Also the file name: contracts/&lt;id&gt;.json.
      </div>

      {mode === "form" ? (
        <div id="builder-form-panel" role="tabpanel" aria-labelledby="builder-tab-form">
          <section className="builder-rules" aria-label="Rules">
            <h3>Rules ({draft.rules.length})</h3>
            {draft.rules.length === 0 && (
              <div className="empty muted">
                A contract needs at least one rule. Add one below.
              </div>
            )}
            {draft.rules.map((rule, index) => {
              const isCollapsed = collapsed.has(index);
              return (
                <article key={index} className="rule-card">
                  <div className="rule-card-head">
                    <button
                      type="button"
                      className="btn small"
                      aria-expanded={!isCollapsed}
                      aria-controls={`rule-body-${index}`}
                      onClick={() => toggleCollapsed(index)}
                    >
                      {isCollapsed ? "▸" : "▾"} Rule {index + 1}
                    </button>
                    <span className="badge blue">{rule.kind}</span>
                    <span className="mono muted rule-card-id">{rule.rule_id || "(no id)"}</span>
                    <label className="rule-kind-select">
                      <span className="muted">kind</span>
                      <select
                        value={rule.kind}
                        aria-label={`Rule ${index + 1} kind`}
                        onChange={(e) => {
                          const kind = e.target.value as RuleKind;
                          replaceRule(index, {
                            ...newRuleDraft(kind),
                            rule_id: rule.rule_id,
                            description: rule.description || "",
                            severity: rule.severity || "regression",
                            rationale: rule.rationale || "",
                          });
                        }}
                      >
                        {RULE_KINDS.map((k) => (
                          <option key={k.kind} value={k.kind}>{k.label}</option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      className="btn small danger"
                      aria-label={`Remove rule ${index + 1}`}
                      onClick={() => removeRule(index)}
                    >
                      Remove
                    </button>
                  </div>
                  {!isCollapsed && (
                    <div id={`rule-body-${index}`} className="rule-card-body">
                      <RuleForm
                        rule={rule}
                        onChange={(patch) => patchRule(index, patch)}
                        paths={paths}
                      />
                    </div>
                  )}
                </article>
              );
            })}
            <div className="add-rule">
              <label>
                Add rule
                <select
                  defaultValue="set_compare"
                  aria-label="New rule kind"
                  onChange={(e) => addRule(e.target.value as RuleKind)}
                  value=""
                >
                  <option value="" disabled>choose a kind…</option>
                  {RULE_KINDS.map((k) => (
                    <option key={k.kind} value={k.kind}>{k.label} — {k.blurb}</option>
                  ))}
                </select>
              </label>
            </div>
          </section>

          <section className="builder-waivers" aria-label="Waivers">
            <h3>Waivers ({draft.waivers.length})</h3>
            <WaiverEditor
              waivers={draft.waivers}
              rules={draft.rules}
              onChange={(waivers) => updateDraft({ ...draft, waivers })}
              onAdd={addWaiver}
            />
          </section>

          <div className="validate-result" aria-live="polite">
            {validation.status === "idle" && <span className="muted">Start editing to validate…</span>}
            {validation.status === "validating" && <span className="muted">Validating…</span>}
            {validation.status === "valid" && (
              <span className="green">
                ✓ Valid contract{validation.ruleCount != null ? `: ${validation.ruleCount} rule(s)` : ""}
              </span>
            )}
            {validation.status === "invalid" && (
              <span className="red">✗ {validation.error}</span>
            )}
          </div>
        </div>
      ) : (
        <div id="builder-json-panel" role="tabpanel" aria-labelledby="builder-tab-json">
          <label className="muted" htmlFor="builder-json">
            Contract JSON (cl-contract/1) — edits sync back to the form when valid
          </label>
          <textarea
            id="builder-json"
            className="code-input"
            rows={24}
            spellCheck={false}
            value={jsonText}
            aria-invalid={jsonError ? true : undefined}
            aria-describedby={jsonError ? "builder-json-error" : undefined}
            onChange={(e) => onJsonText(e.target.value)}
          />
          {jsonError && (
            <div className="field-error" id="builder-json-error" role="alert">
              {jsonError}
            </div>
          )}
          <div className="validate-result" aria-live="polite">
            {validation.status === "valid" && (
              <span className="green">
                ✓ Valid contract{validation.ruleCount != null ? `: ${validation.ruleCount} rule(s)` : ""}
              </span>
            )}
            {validation.status !== "valid" && validation.status !== "idle" && (
              <span className="red">✗ {validation.error}</span>
            )}
            {validation.status === "idle" && <span className="muted">Start editing to validate…</span>}
            {validation.status === "validating" && <span className="muted">Validating…</span>}
          </div>
        </div>
      )}
    </div>
  );
}