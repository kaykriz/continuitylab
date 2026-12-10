// Typed client for the local ContinuityLab API.
// All requests are same-origin in production (FastAPI serves the build) and
// proxied to 127.0.0.1:8765 during development (see vite.config.ts).

export interface Health {
  status: string;
  tool_version: string;
  project_id: string;
}

export interface ProjectInfo {
  project_id: string;
  name: string;
  versions: VersionRef[];
}

export interface VersionRef {
  version_id: string;
  game_id: string;
  label: string;
  adapter: string;
  launch: { command: string[]; env: Record<string, string> };
  metadata: Record<string, string>;
}

export interface Fixture {
  fixture_id: string;
  game_version_id: string;
  schema_version: string;
  sha256: string;
  size_bytes: number;
  description: string;
  tags: string[];
  created_at: string;
}

export interface ContractRule {
  kind: string;
  rule_id: string;
  severity?: string;
  rationale?: string;
  [key: string]: unknown;
}

// Structured waiver record (cl-contract/1). The API accepts and returns these
// as structured data — never as free text (ADR 0009, issue #2).
export interface WaiverScope {
  version_pairs?: [string, string][] | null;
  fixture_tags?: string[] | null;
}

export interface WaiverRecord {
  waiver_id: string;
  rule_id: string;
  justification: string;
  approved_by: string;
  date: string;
  expires?: string | null;
  scope?: WaiverScope | null;
}

export interface Contract {
  schema: string;
  contract_id: string;
  title: string;
  description?: string;
  rules: ContractRule[];
  waivers: WaiverRecord[];
}

export interface ContractListEntry {
  contract_id: string;
  title: string;
  rule_count: number;
  valid: boolean;
  error?: string;
}

export interface ScenarioSummary {
  scenario_id: string;
  title: string;
  path: string;
  action_count: number;
  valid: boolean;
}

export interface Scenario {
  schema?: string;
  scenario_id: string;
  title: string;
  description?: string;
  fixture_id: string;
  baseline_version_id: string;
  candidate_version_id: string;
  actions: { action_id: string; params?: Record<string, unknown>; label?: string }[];
  contracts: string[];
  exploration?: Record<string, unknown> | null;
  check_save_reload: boolean;
}

export interface StepRecord {
  index: number;
  action: { action_id: string; params: Record<string, unknown> };
  baseline_state_hash: string;
  candidate_state_hash: string;
  baseline_observation: Record<string, unknown>;
  candidate_observation: Record<string, unknown>;
  baseline_error: string | null;
  candidate_error: string | null;
  diverged: boolean;
}

export interface RunRecord {
  run_id: string;
  scenario_id: string;
  created_at: string;
  fixture_id: string;
  fixture_hash: string;
  baseline_version_id: string;
  candidate_version_id: string;
  tool_version: string;
  steps: StepRecord[];
  contract_results: {
    contract_id: string;
    overall: string;
    verdicts: {
      rule_id: string;
      kind: string;
      severity: string;
      status: string;
      details: string[];
      binding: Record<string, unknown> | null;
      waiver_id: string | null;
      // Structured waiver record joined by the API at read time from the
      // current contract file (issue #2). Null when the record cannot be
      // resolved; verdict.details keeps the run-time justification text.
      waiver?: WaiverRecord | null;
    }[];
  }[];
  first_divergence: Record<string, unknown> | null;
  verdict: "pass" | "regression" | "waived" | "inconclusive" | "error";
  summary: string;
  reproducibility: Record<string, unknown>;
}

export interface RunListItem {
  run_id: string;
  scenario_id: string;
  created_at: string;
  fixture_id: string;
  baseline_version_id: string;
  candidate_version_id: string;
  verdict: string;
  summary: string;
  reproducibility_hash: string;
}

export interface Job {
  job_id: string;
  kind: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  params: Record<string, unknown>;
  events?: { type?: string; job_id?: string; event: string; data: Record<string, unknown> }[];
  result: unknown;
  error: string | null;
}

// GET /api/runs/{id} returns summary fields + reproducibility_hash at the top
// level, with the full RunRecord nested under `record`.
export interface RunDetailResponse {
  run_id: string;
  scenario_id: string;
  created_at: string;
  fixture_id: string;
  baseline_version_id: string;
  candidate_version_id: string;
  verdict: string;
  summary: string;
  reproducibility_hash: string;
  record: RunRecord;
  // Honest source labelling for the waiver records joined into verdicts.
  waiver_note?: string;
}

// GET /api/profiles/{game_id}/paths — observation path autocomplete candidates
// derived from persisted run records (adapter-declared profiles + stored step
// observations). See src/continuitylab/api/profiles.py for the sourcing notes.
export interface ProfilePathCandidate {
  path: string;
  source: "profile" | "observation";
  kind: "query" | "query_wildcard" | "set_path" | "path" | "skeleton";
}

export interface ProfilePathsResponse {
  game_id: string;
  versions: string[];
  runs_examined: number;
  paths: ProfilePathCandidate[];
  truncated: boolean;
  notes: string[];
}

export interface ExplorationResult {
  outcome: string;
  states_explored: number;
  max_depth_reached: number;
  violations: {
    sequence: { action_id: string }[];
    contract_id: string;
    rule_id: string;
    severity: string;
    details: string[];
    depth: number;
  }[];
  execution_divergences: unknown[];
  error: string | null;
  started_at: string;
  finished_at: string;
  duration_seconds: number;
  limits: Record<string, unknown>;
  seed: number;
  has_regressions: boolean;
  is_conclusive: boolean;
}

export interface Diagnostics {
  tool_version: string;
  project_dir: string;
  paths: Record<string, string>;
  counts: Record<string, number>;
  jobs: Job[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body.detail) detail = String(body.detail);
      else if (body.message) detail = String(body.message);
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, res.status);
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export const api = {
  health: () => request<Health>("/api/health"),
  project: () => request<ProjectInfo>("/api/project"),
  diagnostics: () => request<Diagnostics>("/api/diagnostics"),

  versions: () => request<VersionRef[]>("/api/versions"),
  addVersion: (body: Record<string, unknown>) =>
    request<VersionRef>("/api/versions", { method: "POST", body: JSON.stringify(body) }),
  removeVersion: (id: string) =>
    request<{ removed: boolean }>(`/api/versions/${encodeURIComponent(id)}`, { method: "DELETE" }),

  fixtures: () => request<Fixture[]>("/api/fixtures"),
  fixture: (id: string) => request<Fixture>(`/api/fixtures/${encodeURIComponent(id)}`),
  fixtureHistory: (id: string) =>
    request<unknown[]>(`/api/fixtures/${encodeURIComponent(id)}/history`),
  importFixture: (body: Record<string, unknown>) =>
    request<Fixture>("/api/fixtures/import", { method: "POST", body: JSON.stringify(body) }),

  contracts: () => request<ContractListEntry[]>("/api/contracts"),
  getContractFile: (id: string) =>
    request<Record<string, unknown>>(`/api/contracts/${encodeURIComponent(id)}/file`),
  validateContract: (data: unknown) =>
    request<{ valid: boolean; error?: string; contract?: Contract }>(
      "/api/contracts/validate",
      { method: "POST", body: JSON.stringify({ data }) }
    ),
  // Persist a validated contract file (dashboard builder). The server runs the
  // same strict cl-contract/1 schema before writing; invalid input is rejected.
  saveContract: (contractId: string, data: unknown) =>
    request<{ saved: string; path: string; contract: Contract }>(
      `/api/contracts/${encodeURIComponent(contractId)}`,
      { method: "PUT", body: JSON.stringify({ data }) }
    ),

  // Observation path autocomplete candidates for a game (ADR 0009).
  profilesPaths: (gameId: string) =>
    request<ProfilePathsResponse>(`/api/profiles/${encodeURIComponent(gameId)}/paths`),

  scenarios: () => request<ScenarioSummary[]>("/api/scenarios"),
  scenario: (id: string) => request<Scenario>(`/api/scenarios/${encodeURIComponent(id)}`),
  validateScenario: (data: unknown) =>
    request<{ valid: boolean; error?: string; scenario?: Scenario }>(
      "/api/scenarios/validate",
      { method: "POST", body: JSON.stringify({ data }) }
    ),

  runs: (limit = 100) => request<RunListItem[]>(`/api/runs?limit=${limit}`),
  run: (id: string) => request<RunDetailResponse>(`/api/runs/${encodeURIComponent(id)}`),
  startRun: (body: { scenario_id: string; minimise?: boolean; keep_workdir?: boolean }) =>
    request<{ job_id: string; run_id: string }>("/api/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  explore: (body: { scenario_id: string; keep_workdir?: boolean }) =>
    request<{ job_id: string; run_id: string }>("/api/explore", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  gate: () => request<{ job_id: string }>("/api/gate", { method: "POST" }),

  jobs: (limit = 50) => request<Job[]>(`/api/jobs?limit=${limit}`),
  job: (id: string, includeEvents = false) =>
    request<Job>(`/api/jobs/${encodeURIComponent(id)}?include_events=${includeEvents}`),

  reportUrl: (runId: string, fmt: "md" | "html" | "json") =>
    `/api/runs/${encodeURIComponent(runId)}/report.${fmt}`,
  bundleUrl: (runId: string) => `/api/bundles/${encodeURIComponent(runId)}/download`,
};