import { useEffect, useMemo, useState } from "react";
import { api, WaiverRecord } from "../api";
import { useFetch, useJobs } from "../hooks";
import {
  Panel, VerdictBadge, Loading, ErrorState, JsonView, DiffView,
  CancelJobButton, isCancellable,
} from "../components";

function Meta({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="meta-item">
      <div className="meta-label muted">{label}</div>
      <div className="meta-value">{value}</div>
    </div>
  );
}

// Structured waiver audit trail for a waived verdict (issue #2). The record is
// joined by the API at read time from the current contract file; when it
// cannot be resolved we say so honestly instead of inventing data — the
// run-time justification always remains in the persisted verdict details.
function WaiverDisclosure({
  waiverId,
  waiver,
}: {
  waiverId: string;
  waiver: WaiverRecord | null | undefined;
}) {
  return (
    <details className="waiver-details">
      <summary>
        waiver: <span className="mono">{waiverId}</span>
        {waiver ? "" : " (record unavailable)"}
      </summary>
      {waiver ? (
        <dl className="waiver-facts">
          <div>
            <dt>Approved by</dt>
            <dd>{waiver.approved_by}</dd>
          </div>
          <div>
            <dt>Approved on</dt>
            <dd className="mono">{waiver.date}</dd>
          </div>
          <div>
            <dt>Reason</dt>
            <dd>{waiver.justification}</dd>
          </div>
          <div>
            <dt>Expires</dt>
            <dd className="mono">{waiver.expires || "never"}</dd>
          </div>
          {waiver.scope && (
            <div>
              <dt>Scope</dt>
              <dd className="mono">
                {waiver.scope.version_pairs?.length
                  ? `versions: ${waiver.scope.version_pairs.map((p) => p.join("→")).join(", ")}`
                  : "versions: all"}
                {waiver.scope.fixture_tags?.length
                  ? ` · fixture tags: ${waiver.scope.fixture_tags.join(", ")}`
                  : ""}
              </dd>
            </div>
          )}
        </dl>
      ) : (
        <div className="muted">
          The waiver record is not present in the current contract file (it may have been
          removed or renamed after this run). The run-time justification recorded at
          evaluation time is shown in the details column above.
        </div>
      )}
    </details>
  );
}

export default function RunDetail({ runId }: { runId: string }) {
  const { data, loading, error } = useFetch(() => api.run(runId), [runId]);
  const [selectedStep, setSelectedStep] = useState<number | null>(null);

  // Cancel control (Phase 2): find the job that produced this run, if any,
  // and offer cancellation while it is still non-terminal. The run-detail
  // contract does not guarantee a job link, so this is defensive: an explicit
  // `job_id` on the response wins; otherwise recent jobs are scanned for a
  // non-terminal job referencing this run_id (result or params). When no
  // cancellable job is found, no button is shown — nothing is claimed that the
  // server did not confirm.
  const { jobs, reload: reloadJobs } = useJobs(50);
  const associatedJob = useMemo(() => {
    const explicit = (data as { job_id?: string } | null | undefined)?.job_id;
    if (explicit) {
      const j = jobs.find((x) => x.job_id === explicit);
      return j && isCancellable(j.status) ? j : null;
    }
    return (
      jobs.find((j) => {
        if (!isCancellable(j.status)) return false;
        const result = j.result as { run_id?: string } | null | undefined;
        const params = j.params as { run_id?: string } | null | undefined;
        return result?.run_id === runId || params?.run_id === runId;
      }) || null
    );
  }, [jobs, data, runId]);

  // Keep the associated job state fresh while it is cancellable (the
  // cancelling → cancelled transition must be reflected honestly).
  useEffect(() => {
    if (!associatedJob) return;
    const t = setInterval(reloadJobs, 1500);
    return () => clearInterval(t);
  }, [associatedJob, reloadJobs]);

  if (loading) return <Loading />;
  if (error) return <ErrorState message={error} />;
  if (!data) return null;

  // The API returns summary fields + reproducibility_hash at the top level,
  // with the full RunRecord nested under `record`.
  const rec = data.record;
  const reproducibility = (rec.reproducibility || {}) as Record<string, unknown>;
  const minimisation = reproducibility.minimisation as Record<string, unknown> | undefined;
  const saveReload = reproducibility.save_reload as
    | Record<string, { status: string; error?: string }>
    | undefined;
  const migration = reproducibility.migration as Record<string, unknown> | undefined;

  const step = selectedStep != null ? rec.steps[selectedStep] : null;

  return (
    <div>
      <header className="page-head">
        <div>
          <div className="muted"><a className="link" href="#/runs">← runs</a></div>
          <h1>
            Run <span className="mono">{data.run_id.slice(0, 16)}…</span>{" "}
            <VerdictBadge verdict={data.verdict} />
          </h1>
          <div className="muted">{data.summary}</div>
        </div>
        <div className="page-actions">
          {/* Capability 10: self-contained HTML report via the Phase-2
              /api/reports/{run_id}.html endpoint (download attribute so the
              browser saves it rather than navigating). The Phase-1 inline
              Markdown/HTML/JSON links are kept unchanged. */}
          <a
            className="btn primary"
            href={api.reportHtmlUrl(data.run_id)}
            download
            aria-label={`Download self-contained HTML report for run ${data.run_id}`}
          >
            Download report
          </a>
          <a className="btn" href={api.reportUrl(data.run_id, "md")} target="_blank" rel="noreferrer">Markdown</a>
          <a className="btn" href={api.reportUrl(data.run_id, "html")} target="_blank" rel="noreferrer">HTML</a>
          <a className="btn" href={api.reportUrl(data.run_id, "json")} target="_blank" rel="noreferrer">JSON</a>
          <a className="btn" href={api.bundleUrl(data.run_id)}>Bundle</a>
          {associatedJob && (
            <CancelJobButton
              jobId={associatedJob.job_id}
              onAccepted={reloadJobs}
              label={`Cancel job (${associatedJob.status})`}
            />
          )}
        </div>
      </header>

      <Panel title="Run metadata">
        <div className="meta-grid">
          <Meta label="scenario" value={data.scenario_id} />
          <Meta label="fixture" value={<span className="mono">{data.fixture_id}</span>} />
          <Meta label="baseline" value={data.baseline_version_id} />
          <Meta label="candidate" value={data.candidate_version_id} />
          <Meta label="tool" value={rec.tool_version} />
          <Meta label="created" value={new Date(rec.created_at).toLocaleString()} />
          <Meta label="reproducibility hash" value={<span className="mono">{(data.reproducibility_hash || "").slice(0, 16)}…</span>} />
        </div>
      </Panel>

      {rec.first_divergence && (
        <Panel title="First meaningful divergence">
          <div className="divergence">
            <strong>step {String(rec.first_divergence.step_index)} ({String(rec.first_divergence.action_id)})</strong>
            {" — "}
            <span className="red">{String(rec.first_divergence.reason)}</span>
            {rec.first_divergence.detail ? <div className="muted">{String(rec.first_divergence.detail)}</div> : null}
          </div>
        </Panel>
      )}

      {minimisation && (
        <Panel title="Minimised reproduction">
          <div className="minimised-seq">
            {(minimisation.minimised_sequence as { action_id: string }[] | undefined)?.map((a, i) => (
              <span key={i}>
                {i > 0 && <span className="muted"> → </span>}
                <code>{a.action_id}</code>
              </span>
            ))}
          </div>
          <div className="muted">
            {String(minimisation.label)} — reproduced: {minimisation.reproduced ? "yes" : "no"} ·
            fresh-run validations: {String(minimisation.runs_performed)} ·
            dependency-invalid skipped: {String(minimisation.invalid_candidates)}
          </div>
        </Panel>
      )}

      <Panel title="Contract results">
        {rec.contract_results.length === 0 ? (
          <div className="muted">No contracts were evaluated for this run.</div>
        ) : (
          rec.contract_results.map((cr) => (
            <div key={cr.contract_id} className="contract-block">
              <div className="contract-head">
                <strong>{cr.contract_id}</strong> <VerdictBadge verdict={cr.overall} />
              </div>
              <table className="table small">
                <thead>
                  <tr><th>rule</th><th>kind</th><th>status</th><th>details</th></tr>
                </thead>
                <tbody>
                  {cr.verdicts.map((v) => (
                    <tr key={v.rule_id}>
                      <td className="mono">{v.rule_id}</td>
                      <td className="muted">{v.kind}</td>
                      <td><VerdictBadge verdict={v.status === "violated" ? "regression" : v.status === "waived" ? "waived" : v.status === "pass" ? "pass" : "inconclusive"} /></td>
                      <td className="muted">
                        {v.details.join("; ") || "—"}
                        {v.waiver_id ? (
                          <WaiverDisclosure waiverId={v.waiver_id} waiver={v.waiver} />
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))
        )}
        {data.waiver_note && (
          <div className="field-hint muted">{data.waiver_note}</div>
        )}
      </Panel>

      <Panel title={`Action steps (${rec.steps.length})`}>
        {rec.steps.length === 0 ? (
          <div className="muted">No steps recorded.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>#</th><th>action</th><th>baseline hash</th><th>candidate hash</th>
                <th>diverged</th><th>errors</th>
              </tr>
            </thead>
            <tbody>
              {rec.steps.map((s) => {
                const errors = [s.baseline_error, s.candidate_error].filter(Boolean).join("; ");
                return (
                  <tr
                    key={s.index}
                    className={selectedStep === s.index ? "selected clickable" : "clickable"}
                    onClick={() => setSelectedStep(s.index)}
                  >
                    <td>{s.index}</td>
                    <td className="mono">{s.action.action_id}</td>
                    <td className="mono muted">{(s.baseline_state_hash || "").slice(0, 10)}…</td>
                    <td className="mono muted">{(s.candidate_state_hash || "").slice(0, 10)}…</td>
                    <td>{s.diverged ? <span className="red">yes</span> : "no"}</td>
                    <td className="muted">{errors || "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Panel>

      {step && (
        <Panel title={`State diff — step ${step.index} (${step.action.action_id})`}>
          <DiffView baseline={step.baseline_observation} candidate={step.candidate_observation} />
        </Panel>
      )}

      {(saveReload || migration) && (
        <Panel title="Reproducibility checks">
          {saveReload && (
            <div className="check-block">
              <strong>Save/reload consistency</strong>
              <ul>
                {Object.entries(saveReload).map(([side, outcome]) => (
                  <li key={side}>{side}: {outcome.status}{outcome.error ? ` — ${outcome.error}` : ""}</li>
                ))}
              </ul>
            </div>
          )}
          {migration && (
            <div className="check-block">
              <strong>Save migration (candidate)</strong>
              <JsonView value={migration} />
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}