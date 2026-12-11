import { useEffect, useMemo, useState } from "react";
import { api, ApiError, MatrixCell, MatrixRunDetail } from "../api";
import { useFetch, useJob } from "../hooks";
import {
  Panel, VerdictBadge, JobBadge, Loading, ErrorState, EmptyState, JsonView,
  CancelJobButton, isCancellable,
} from "../components";

// Capability 7 — batch matrix runs (ADR 0011).
//
// POST /api/matrix/runs {project, scenario_id, fixture_ids, baseline_version,
// candidate_version} → job; GET /api/matrix/runs/{id} → {cells, summary,
// deterministic_substrate}; GET /api/matrix/runs → list.
//
// Honesty invariants (ADR 0011):
// - deterministic_substrate === false → a prominent banner says results are
//   inconclusive; pass/fail is never presented as trustworthy.
// - deterministic_substrate missing → the view says the substrate status was
//   not reported (it does not assume "true").
// - Partial cell failures are rendered per-cell, never aggregated away.
// - A missing endpoint (404) is surfaced as "not available in this build",
//   never as an empty matrix.

function notAvailableMessage(e: unknown, endpoint: string): string | null {
  if (e instanceof ApiError && e.status === 404) {
    return `The ${endpoint} endpoint is not available in this server build (Phase-2 engine track pending).`;
  }
  return null;
}

function cellField(cell: MatrixCell, ...keys: string[]): string | null {
  for (const k of keys) {
    const v = cell[k];
    if (typeof v === "string" && v) return v;
  }
  return null;
}

/** Extract a matrix-run id from a job result, defensively. */
function runIdFromResult(result: unknown): string | null {
  if (!result || typeof result !== "object") return null;
  const r = result as Record<string, unknown>;
  for (const key of ["matrix_id", "run_id", "matrix_run_id", "id"]) {
    if (typeof r[key] === "string" && r[key]) return r[key] as string;
  }
  // Some engines nest: result.result = {matrix_id, ...}
  if (r.result && typeof r.result === "object") {
    return runIdFromResult(r.result);
  }
  return null;
}

/** Does the job result already carry the matrix-run payload? */
function resultHasMatrixPayload(result: unknown): boolean {
  if (!result || typeof result !== "object") return false;
  const r = result as Record<string, unknown>;
  return "cells" in r || "summary" in r || "deterministic_substrate" in r;
}

function MatrixBanner({ substrate }: { substrate: boolean | null | undefined }) {
  if (substrate === false) {
    return (
      <div className="banner-inconclusive" role="alert">
        <strong>⚠ Results inconclusive.</strong> The determinism substrate is{" "}
        <strong>not</strong> established for this matrix run (deterministic_substrate = false).
        Per ADR 0011 the engine refuses to present pass/fail as trustworthy here — the verdicts
        below may be flaky and must not be used for release decisions.
      </div>
    );
  }
  if (substrate === true) {
    return (
      <div className="banner-substrate-ok" role="status">
        Deterministic substrate confirmed for this matrix run — verdicts below are trustworthy.
      </div>
    );
  }
  return (
    <div className="banner-substrate-unknown" role="status">
      Substrate status not reported by this server build (deterministic_substrate absent) —
      verdict reliability is <strong>unknown</strong>; treat results with caution.
    </div>
  );
}

function SummaryCounts({ summary }: { summary: Record<string, unknown> }) {
  const entries = Object.entries(summary);
  if (entries.length === 0) {
    return <div className="muted">Summary not reported by this server build.</div>;
  }
  // Engine summary keys (ADR 0011): passed / waived / regressed / inconclusive.
  const VERDICT_KEY: Record<string, string> = {
    passed: "pass",
    waived: "waived",
    regressed: "regression",
    inconclusive: "inconclusive",
  };
  return (
    <div className="filter-row matrix-summary">
      {entries.map(([key, value]) => {
        if (typeof value === "number" || typeof value === "string") {
          const mapped = VERDICT_KEY[key];
          return (
            <span key={key} className="chip">
              {mapped ? <VerdictBadge verdict={mapped} /> : <strong>{key}</strong>}{" "}
              {String(value)}
            </span>
          );
        }
        return (
          <span key={key} className="chip" title={JSON.stringify(value)}>
            <strong>{key}</strong>: {JSON.stringify(value)}
          </span>
        );
      })}
    </div>
  );
}

function CellGrid({
  cells,
  recordBaseline,
  recordCandidate,
}: {
  cells: MatrixCell[];
  recordBaseline?: string;
  recordCandidate?: string;
}) {
  if (cells.length === 0) {
    return <EmptyState>The matrix run reported no cells.</EmptyState>;
  }
  return (
    <table className="table matrix-grid">
      <thead>
        <tr>
          <th>fixture</th>
          <th>version pair</th>
          <th>verdict</th>
          <th>notes</th>
          <th>run</th>
        </tr>
      </thead>
      <tbody>
        {cells.map((cell, i) => {
          const fixture = cellField(cell, "fixture_id", "fixture");
          const baseline = cellField(cell, "baseline_version_id", "baseline_version", "baseline") || recordBaseline;
          const candidate = cellField(cell, "candidate_version_id", "candidate_version", "candidate") || recordCandidate;
          const verdict = cellField(cell, "verdict", "result", "status");
          const runId = cellField(cell, "run_id", "run");
          const reason = cellField(cell, "reason");
          const regressionPaths = Array.isArray(cell.regression_paths)
            ? (cell.regression_paths as unknown[]).length
            : 0;
          const notes: string[] = [];
          if (reason) notes.push(reason);
          if (regressionPaths > 0) notes.push(`${regressionPaths} regression path(s)`);
          return (
            <tr key={runId || `${fixture}-${baseline}-${candidate}-${i}`} className={verdict === "regression" || verdict === "error" ? "matrix-cell-bad" : verdict === "pass" ? "matrix-cell-good" : ""}>
              <td>{fixture || "—"}</td>
              <td className="muted">
                {baseline || "?"} → {candidate || "?"}
              </td>
              <td>{verdict ? <VerdictBadge verdict={verdict} /> : "—"}</td>
              <td className="muted">{notes.length > 0 ? notes.join(" · ") : "—"}</td>
              <td>
                {runId ? (
                  <a className="link mono" href={`#/runs/${encodeURIComponent(runId)}`}>
                    {runId.slice(0, 12)}…
                  </a>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export default function Matrix() {
  const project = useFetch(() => api.project(), []);
  const scenarios = useFetch(() => api.scenarios(), []);
  const fixtures = useFetch(() => api.fixtures(), []);
  const versions = useFetch(() => api.versions(), []);

  const [scenarioId, setScenarioId] = useState("");
  const [fixtureIds, setFixtureIds] = useState<string[]>([]);
  const [baseline, setBaseline] = useState("");
  const [candidate, setCandidate] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [launchedMatrixId, setLaunchedMatrixId] = useState<string | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const { job, error: jobError } = useJob(jobId);

  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [detail, setDetail] = useState<MatrixRunDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Past matrix runs (GET /api/matrix/runs). A missing endpoint degrades to an
  // honest note; the launch/detail flow still works if only the list is absent.
  const [pastRuns, setPastRuns] = useState<unknown[] | null>(null);
  const [pastRunsError, setPastRunsError] = useState<string | null>(null);
  const [pastRunsTick, setPastRunsTick] = useState(0);

  useEffect(() => {
    let alive = true;
    api
      .matrixRuns()
      .then((list) => {
        if (!alive) return;
        setPastRuns(Array.isArray(list) ? list : []);
        setPastRunsError(null);
      })
      .catch((e) => {
        if (!alive) return;
        setPastRuns(null);
        setPastRunsError(
          notAvailableMessage(e, "/api/matrix/runs") ||
          (e instanceof Error ? e.message : String(e))
        );
      });
    return () => {
      alive = false;
    };
  }, [pastRunsTick]);

  const loadDetail = async (id: string) => {
    setSelectedRunId(id);
    setDetailLoading(true);
    setDetailError(null);
    try {
      const d = await api.matrixRun(id);
      setDetail(d);
    } catch (e) {
      setDetail(null);
      setDetailError(
        notAvailableMessage(e, `/api/matrix/runs/${id}`) ||
        (e instanceof Error ? e.message : String(e))
      );
    } finally {
      setDetailLoading(false);
    }
  };

  // When the launch job finishes successfully, load the matrix-run detail.
  // Preferred path: the matrix_id returned by POST /api/matrix/runs. Fallback:
  // extract it defensively from the job result.
  useEffect(() => {
    if (!job || job.status !== "succeeded") return;
    if (launchedMatrixId) {
      loadDetail(launchedMatrixId);
      return;
    }
    const result = job.result;
    if (resultHasMatrixPayload(result)) {
      setDetail(result as MatrixRunDetail);
      setDetailError(null);
      setSelectedRunId(runIdFromResult(result) || selectedRunId);
      return;
    }
    const id = runIdFromResult(result);
    if (id) {
      loadDetail(id);
    } else {
      setDetailError(
        "The matrix job succeeded but its result did not identify a matrix run " +
        "(no matrix_id/run_id/matrix_run_id/id field found). Raw result shown below."
      );
      setDetail(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status]);

  const toggleFixture = (id: string) => {
    setFixtureIds((prev) =>
      prev.includes(id) ? prev.filter((f) => f !== id) : [...prev, id]
    );
  };

  const launch = async () => {
    setLaunchError(null);
    if (!project.data) return;
    try {
      const res = await api.startMatrixRun({
        project: project.data.project_id,
        scenario_id: scenarioId,
        fixture_ids: fixtureIds,
        baseline_version: baseline,
        candidate_version: candidate,
      });
      const id = typeof res?.job_id === "string" ? res.job_id : null;
      if (!id) {
        setLaunchError("The server accepted the matrix launch but returned no job_id.");
        return;
      }
      setJobId(id);
      setLaunchedMatrixId(typeof res?.matrix_id === "string" ? res.matrix_id : null);
      setDetail(null);
      setDetailError(null);
      setSelectedRunId(null);
    } catch (e) {
      setLaunchError(
        notAvailableMessage(e, "/api/matrix/runs") ||
        (e instanceof Error ? e.message : String(e))
      );
    }
  };

  const canLaunch =
    !!scenarioId && fixtureIds.length > 0 && !!baseline && !!candidate &&
    !(job && isCancellable(job.status));

  const cells = useMemo(() => {
    if (!detail) return null;
    return Array.isArray(detail.cells) ? (detail.cells as MatrixCell[]) : null;
  }, [detail]);

  if (project.loading || scenarios.loading || fixtures.loading || versions.loading) {
    return <Loading />;
  }
  if (project.error) return <ErrorState message={project.error} />;

  const versionList = versions.data || [];
  const fixtureList = fixtures.data || [];
  const scenarioList = scenarios.data || [];

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Matrix runs</h1>
          <div className="muted">
            Batch compatibility testing: one scenario × many fixtures × one version pair (ADR 0011)
          </div>
        </div>
      </header>

      <Panel title="Launch a matrix run">
        <div className="form-row">
          <label>
            Scenario
            <select
              value={scenarioId}
              onChange={(e) => setScenarioId(e.target.value)}
              aria-label="Matrix scenario"
            >
              <option value="">— select —</option>
              {scenarioList.map((s) => (
                <option key={s.scenario_id} value={s.scenario_id}>{s.scenario_id}</option>
              ))}
            </select>
          </label>
          <label>
            Baseline version
            <select
              value={baseline}
              onChange={(e) => setBaseline(e.target.value)}
              aria-label="Baseline version"
            >
              <option value="">— select —</option>
              {versionList.map((v) => (
                <option key={v.version_id} value={v.version_id}>{v.version_id}</option>
              ))}
            </select>
          </label>
          <label>
            Candidate version
            <select
              value={candidate}
              onChange={(e) => setCandidate(e.target.value)}
              aria-label="Candidate version"
            >
              <option value="">— select —</option>
              {versionList.map((v) => (
                <option key={v.version_id} value={v.version_id}>{v.version_id}</option>
              ))}
            </select>
          </label>
        </div>

        <fieldset className="fixture-picker">
          <legend>Fixtures ({fixtureIds.length} selected)</legend>
          {fixtureList.length === 0 ? (
            <div className="muted">No fixtures in the museum yet — import one from the Save Museum view.</div>
          ) : (
            fixtureList.map((f) => (
              <label key={f.fixture_id} className="fixture-option">
                <input
                  type="checkbox"
                  checked={fixtureIds.includes(f.fixture_id)}
                  onChange={() => toggleFixture(f.fixture_id)}
                  aria-label={`Fixture ${f.fixture_id}`}
                />
                <span className="mono">{f.fixture_id}</span>
                {f.tags.length > 0 && <span className="muted"> · {f.tags.join(", ")}</span>}
              </label>
            ))
          )}
        </fieldset>

        <div className="form-row">
          <button className="btn primary" disabled={!canLaunch} onClick={launch}>
            Launch matrix run
          </button>
          {job && isCancellable(job.status) && (
            <CancelJobButton jobId={job.job_id} onAccepted={() => setPastRunsTick((t) => t + 1)} />
          )}
        </div>

        {launchError && (
          <div className="error-box" role="alert">{launchError}</div>
        )}
      </Panel>

      {job && (
        <Panel title="Matrix job">
          <div className="job-head">
            <JobBadge status={job.status} />
            <span className="muted mono">{job.job_id}</span>
            {job.status === "cancelling" && (
              <span className="yellow">cancellation requested — waiting for the job to stop</span>
            )}
          </div>
          {job.events && job.events.length > 0 && (
            <div className="event-log">
              {job.events.slice(-40).map((ev, i) => (
                <div key={i} className="event-line">
                  <span className="mono">{ev.event}</span>
                  {ev.data && Object.keys(ev.data).length > 0 && (
                    <span className="muted"> {JSON.stringify(ev.data)}</span>
                  )}
                </div>
              ))}
            </div>
          )}
          {job.status === "failed" && job.error && <div className="red">{job.error}</div>}
          {job.status === "cancelled" && (
            <div className="muted">The matrix job was cancelled. No matrix results to show.</div>
          )}
          {jobError && <div className="red">Job error: {jobError}</div>}
        </Panel>
      )}

      <Panel
        title="Matrix run detail"
        actions={
          selectedRunId ? (
            <span className="muted mono">{selectedRunId.slice(0, 16)}…</span>
          ) : undefined
        }
      >
        {detailLoading ? (
          <Loading />
        ) : detailError ? (
          <div className="error-box" role="alert">{detailError}</div>
        ) : !detail ? (
          <EmptyState>
            No matrix run selected. Launch one above, or pick one from the list below.
          </EmptyState>
        ) : (
          <>
            <MatrixBanner substrate={detail.deterministic_substrate} />
            {detail.summary && typeof detail.summary === "object" && (
              <SummaryCounts summary={detail.summary as Record<string, unknown>} />
            )}
            {cells ? (
              <CellGrid
                cells={cells}
                recordBaseline={detail.baseline_version_id}
                recordCandidate={detail.candidate_version_id}
              />
            ) : detail.cells ? (
              <>
                <div className="muted">
                  The <span className="mono">cells</span> payload is not a list in this server
                  build; shown raw rather than guessed:
                </div>
                <JsonView value={detail.cells} />
              </>
            ) : (
              <EmptyState>The matrix run reported no cells.</EmptyState>
            )}
          </>
        )}
      </Panel>

      <Panel
        title="Previous matrix runs"
        actions={
          <button className="btn" onClick={() => setPastRunsTick((t) => t + 1)}>Refresh</button>
        }
      >
        {pastRunsError ? (
          <div className="empty muted">{pastRunsError}</div>
        ) : pastRuns === null ? (
          <Loading />
        ) : pastRuns.length === 0 ? (
          <EmptyState>No matrix runs recorded yet.</EmptyState>
        ) : (
          <table className="table">
            <thead>
              <tr><th>matrix run</th><th>scenario</th><th>status</th><th>created</th><th></th></tr>
            </thead>
            <tbody>
              {pastRuns.map((r, i) => {
                const rec = (r || {}) as Record<string, unknown>;
                const id = typeof rec.matrix_id === "string" ? rec.matrix_id
                  : typeof rec.run_id === "string" ? rec.run_id
                  : typeof rec.matrix_run_id === "string" ? rec.matrix_run_id
                  : typeof rec.id === "string" ? rec.id : null;
                const scenario = typeof rec.scenario_id === "string" ? rec.scenario_id : "—";
                const status = typeof rec.status === "string" ? rec.status : "—";
                const created = typeof rec.created_at === "string" ? rec.created_at : "";
                return (
                  <tr key={id || i}>
                    <td className="mono">{id ? `${id.slice(0, 16)}…` : "—"}</td>
                    <td>{scenario}</td>
                    <td>{status !== "—" ? <JobBadge status={status} /> : "—"}</td>
                    <td className="muted">{created ? new Date(created).toLocaleString() : "—"}</td>
                    <td>
                      {id && (
                        <button className="btn" onClick={() => loadDetail(id)}>
                          View
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}