import { api } from "../api";
import { useFetch, useJobs, navigate } from "../hooks";
import {
  Panel, Stat, VerdictBadge, JobBadge, Loading, ErrorState, EmptyState,
  CancelJobButton, isCancellable,
} from "../components";

export default function Overview() {
  const project = useFetch(() => api.project(), []);
  const diag = useFetch(() => api.diagnostics(), []);
  const runs = useFetch(() => api.runs(8), []);
  // Phase 2: recent jobs with the cancellation control. Polls while any job
  // is non-terminal so queued/running/cancelling states stay honest.
  const { jobs, error: jobsError, reload: reloadJobs } = useJobs(20);

  if (project.loading || diag.loading) return <Loading />;
  if (project.error) return <ErrorState message={project.error} />;
  if (!project.data) return null;

  const counts = diag.data?.counts || {};
  const recent = runs.data || [];

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>{project.data.name}</h1>
          <div className="muted">
            project {project.data.project_id} · {project.data.versions.length} version(s)
          </div>
        </div>
        <div className="page-actions">
          <button className="btn" onClick={() => navigate("/runs")}>View runs</button>
          <button className="btn primary" onClick={() => navigate("/explore")}>Explore</button>
        </div>
      </header>

      <div className="stat-grid">
        <Stat label="Versions" value={counts.versions ?? project.data.versions.length} />
        <Stat label="Fixtures" value={counts.fixtures ?? "—"} />
        <Stat label="Scenarios" value={counts.scenarios ?? "—"} />
        <Stat label="Contracts" value={counts.contracts ?? "—"} />
        <Stat label="Runs" value={counts.runs ?? "—"} />
      </div>

      <Panel
        title="Recent runs"
        actions={<a className="link" href="#/runs">all runs →</a>}
      >
        {runs.loading ? (
          <Loading />
        ) : runs.error ? (
          <ErrorState message={runs.error} />
        ) : recent.length === 0 ? (
          <EmptyState>
            No runs yet. Create a scenario and run it, or explore an action space.
          </EmptyState>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>run</th>
                <th>scenario</th>
                <th>candidate</th>
                <th>verdict</th>
                <th>created</th>
              </tr>
            </thead>
            <tbody>
              {recent.map((r) => (
                <tr key={r.run_id} onClick={() => navigate(`/runs/${r.run_id}`)} className="clickable">
                  <td className="mono">{r.run_id.slice(0, 12)}…</td>
                  <td>{r.scenario_id}</td>
                  <td>{r.candidate_version_id}</td>
                  <td><VerdictBadge verdict={r.verdict} /></td>
                  <td className="muted">{new Date(r.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <Panel
        title="Recent jobs"
        actions={<span className="muted">cancellation available on queued/running jobs</span>}
      >
        {jobsError ? (
          <ErrorState message={jobsError} />
        ) : jobs.length === 0 ? (
          <EmptyState>No jobs recorded yet.</EmptyState>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>job</th>
                <th>kind</th>
                <th>status</th>
                <th>created</th>
                <th>actions</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.job_id}>
                  <td className="mono">{j.job_id.slice(0, 16)}…</td>
                  <td>{j.kind}</td>
                  <td>
                    <JobBadge status={j.status} />
                    {j.status === "cancelling" && (
                      <span className="yellow"> — cancellation requested</span>
                    )}
                  </td>
                  <td className="muted">{new Date(j.created_at).toLocaleString()}</td>
                  <td>
                    {isCancellable(j.status) ? (
                      <CancelJobButton jobId={j.job_id} onAccepted={reloadJobs} />
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}