// Shared types and constants for the visual behavioural contract builder
// (ADR 0009). The builder edits a single `ContractDraft` object as the source
// of truth; the JSON escape hatch is a two-way view of the same object.

import { WaiverRecord } from "../api";

export const CONTRACT_SCHEMA = "cl-contract/1";

export const RULE_ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

export type RuleKind =
  | "pattern_preservation"
  | "value_compare"
  | "set_compare"
  | "numeric_delta";

export const RULE_KINDS: { kind: RuleKind; label: string; blurb: string }[] = [
  {
    kind: "pattern_preservation",
    label: "Pattern preservation",
    blurb: "A structure matched on the baseline must also match on the candidate.",
  },
  {
    kind: "value_compare",
    label: "Value compare",
    blurb: "Compare a baseline value with a candidate value, or against a literal.",
  },
  {
    kind: "set_compare",
    label: "Set compare",
    blurb: "Compare two list-valued paths as unordered sets.",
  },
  {
    kind: "numeric_delta",
    label: "Numeric delta",
    blurb: "candidate − baseline must stay within a tolerance (wildcards supported).",
  },
];

export const SEVERITIES = ["regression", "warning", "info"] as const;

export const COMPARE_OPS = ["eq", "ne", "lt", "lte", "gt", "gte"] as const;
export const PRESENCE_OPS = ["exists", "missing"] as const;
export const ALL_OPS = [...COMPARE_OPS, ...PRESENCE_OPS];

export const SET_OPS = ["superset", "subset", "equal", "disjoint"] as const;

// -- draft shapes -------------------------------------------------------------

export interface RuleDraft {
  kind: RuleKind;
  rule_id: string;
  description?: string;
  severity?: string;
  rationale?: string;
  [key: string]: unknown;
}

export interface WaiverDraft extends WaiverRecord {
  // UI-only: whether the optional scope section is being edited.
  _scopeEnabled?: boolean;
}

export interface ContractDraft {
  schema: string;
  contract_id: string;
  title: string;
  description: string;
  rules: RuleDraft[];
  waivers: WaiverDraft[];
  [key: string]: unknown;
}

// Strips UI-only keys before sending to the API (the strict schema forbids
// extra fields).
export function toContractPayload(draft: ContractDraft): Record<string, unknown> {
  const waivers = draft.waivers.map(({ _scopeEnabled, ...rest }) => {
    void _scopeEnabled;
    return rest;
  });
  // `_form` is a UI-only discriminator for value_compare rules.
  const rules = draft.rules.map(({ _form, ...rest }) => {
    void _form;
    return rest;
  });
  const { waivers: _ow, rules: _or, ...rest } = draft;
  void _ow;
  void _or;
  return { ...rest, rules, waivers };
}

export function newRuleDraft(kind: RuleKind): RuleDraft {
  const base: RuleDraft = {
    kind,
    rule_id: "",
    description: "",
    severity: "regression",
    rationale: "",
  };
  switch (kind) {
    case "pattern_preservation":
      return { ...base, when: {}, then: {} };
    case "value_compare":
      return { ...base, op: "eq", _form: "cross", baseline_path: "", candidate_path: "" };
    case "set_compare":
      return { ...base, set_op: "superset", baseline_path: "", candidate_path: "" };
    case "numeric_delta":
      return {
        ...base,
        baseline_path: "",
        candidate_path: "",
        tolerance: 0,
        exclude_skeletons: [],
      };
  }
}

export function newWaiverDraft(ruleId: string): WaiverDraft {
  return {
    waiver_id: "",
    rule_id: ruleId,
    justification: "",
    approved_by: "",
    date: new Date().toISOString().slice(0, 10),
    expires: null,
    scope: null,
    _scopeEnabled: false,
  };
}

// Normalises a parsed contract file into a draft (fills optional fields,
// drops nothing the user may have authored).
export function toDraft(data: Record<string, unknown>): ContractDraft {
  const draft: ContractDraft = {
    schema: typeof data.schema === "string" ? data.schema : CONTRACT_SCHEMA,
    contract_id: typeof data.contract_id === "string" ? data.contract_id : "",
    title: typeof data.title === "string" ? data.title : "",
    description: typeof data.description === "string" ? data.description : "",
    rules: Array.isArray(data.rules)
      ? (data.rules as RuleDraft[]).map((r) => ({ ...r }))
      : [],
    waivers: Array.isArray(data.waivers)
      ? (data.waivers as WaiverDraft[]).map((w) => ({
          ...w,
          _scopeEnabled: Boolean(w.scope),
        }))
      : [],
  };
  // Preserve any additional top-level keys the file carried.
  for (const [key, value] of Object.entries(data)) {
    if (!(key in draft)) draft[key] = value;
  }
  return draft;
}

export const TEMPLATE: ContractDraft = {
  schema: CONTRACT_SCHEMA,
  contract_id: "my-contract",
  title: "My behavioural contract",
  description: "",
  rules: [
    {
      kind: "set_compare",
      rule_id: "abilities-superset",
      description: "",
      severity: "regression",
      rationale: "",
      set_op: "superset",
      baseline_path: "abilities.unlocked",
      candidate_path: "abilities.unlocked",
    },
  ],
  waivers: [],
};

// -- pattern helpers -----------------------------------------------------------

export function isCapture(token: unknown): token is string {
  return typeof token === "string" && token.startsWith("$") && token !== "$$";
}

// Guided templates for pattern_preservation when/then (the guided editor is
// assistance, not a full visual pattern language — ADR 0009).
export const PATTERN_TEMPLATES: { label: string; when: unknown; then: unknown }[] = [
  {
    label: "Custom…",
    when: null,
    then: null,
  },
  {
    label: "Completed quests stay completed",
    when: { quests: { $quest_id: { status: "completed" } } },
    then: { quests: { $quest_id: { status: "completed" } } },
  },
  {
    label: "Accessible regions stay accessible",
    when: { world: { regions: { $region: { accessible: true } } } },
    then: { world: { regions: { $region: { accessible: true } } } },
  },
  {
    label: "Unlocked abilities keep their flags",
    when: { abilities: { $any: { unlocked: "$flags" } } },
    then: { abilities: { $any: { unlocked: "$flags" } } },
  },
  {
    label: "Any true flag stays true",
    when: { $flag: true },
    then: { $flag: true },
  },
];