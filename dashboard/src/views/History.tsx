import { useEffect, useMemo, useState } from "react";
import { api, ApiError, HistoryRow } from "../api";
import { useFetch } from "../hooks";
import { Panel, VerdictBadge, Loading, ErrorState, EmptyState } from "../components";

// Capability 8 — compatibility history across game versions.
//
// Source: GET /api/history?game_id= (the compatibility_history ledger:
// fixture × candidate version × run × verdict over time). The row shape is
// engine-defined; fields are read defensively and missing fields render as
// "—" rather than being invented. If the endpoint is not present in this
// server build (Phase-2 engine track pending), the 404 is surfaced honestly
// instead of being shown as an empty ledger.

function pick(row: HistoryRow, ...keys: string[]): string | null {
  for (const k of keys) {
    const v = row[k];
    if (typeof v === "string" && v) return v;
  }
  return null;
}

export default function History() {
  const project = useFetch(() => api.project(), []);
  const versions = useFetch(() => api.versions(), []);
  const [gameId, setGameId] = useState<string>("");

  const gameIds = useMemo(() => {
    const ids = new Set<string>();
    for (const v of versions.data || []) if (v.game_id) ids.add(v.game_id);
    return [...ids].sort();
  }, [versions.data]);

  useEffect(() => {
    if (!gameId && gameIds.length > 0) setGameId(gameIds[0]);
  }, [gameId, gameIds]);

  const [rows, setRows] = useState<HistoryRow[] | null>(null);
  const [rowsError, setRowsError] = useState<{ message: string; notAvailable: boolean } | null>(null);
  const [loadingRows, setLoadingRows] = useState(false);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    if (!gameId) return;
    let alive = true;
    setLoadingRows(true);
    setRowsError(null);
    api
      .history(gameId)
      .then((r) => {
        if (!alive) return;
        setRows(Array.isArray(r) ? r : []);
        setLoadingRows(false);
      })
      .catch((e) => {
        if (!alive) return;
        setRows(null);
        setRowsError({
          message: e instanceof Error ? e.message : String(e),
          notAvailable: e instanceof ApiError && e.status === 404,
        });
        setLoadingRows(false);
      });
    return () => {
      alive = false;
    };
  }, [gameId, reloadTick]);

  const sorted = useMemo(() => {
    const list = [...(rows || [])];
    list.sort((a, b) => {
      const at = pick(a, "created_at", "timestamp", "recorded_at") || "";
      const bt = pick(b, "created_at", "timestamp", "recorded_at") || "";
      return bt.localeCompare(at);
    });
    return list;
  }, [rows]);

  const verdictCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const r of sorted) {
      const v = pick(r, "verdict", "result") || "unknown";
      counts[v] = (counts[v] || 0) + 1;
    }
    return counts;
  }, [sorted]);

  if (project.loading || versions.loading) return <Loading />;
  if (project.error) return <ErrorState message={project.error} />;

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Compatibility history</h1>
          <div className="muted">
            The ledger of fixture × version verdicts recorded over time (capability 8)
          </div>
        </div>
      </header>

      <Panel title="Game">
        {gameIds.length === 0 ? (
          <EmptyState>No versions registered yet — add a version first.</EmptyState>
        ) : (
          <div className="form-row">
            <label>
              Game
              <select
                value={gameId}
                onChange={(e) => setGameId(e.target.value)}
                aria-label="Game for compatibility history"
              >
                {gameIds.map((g) => (
                  <option key={g} value={g}>{g}</option>
                ))}
              </select>
            </label>
            <button className="btn" onClick={() => setReloadTick((t) => t + 1)}>
              Refresh
            </button>
          </div>
        )}
      </Panel>

      {gameId && (
        <>
          {Object.keys(verdictCounts).length > 0 && (
            <div className="filter-row history-summary">
              {Object.entries(verdictCounts)
                .sort((a, b) => b[1] - a[1])
                .map(([v, n]) => (
                  <span key={v} className="chip">
                    <VerdictBadge verdict={v} /> {n}
                  </span>
                ))}
            </div>
          )}

          <Panel title={`History for ${gameId}`}>
            {loadingRows ? (
              <Loading />
            ) : rowsError ? (
              rowsError.notAvailable ? (
                <div className="empty muted">
                  The <span className="mono">/api/history</span> endpoint is not available in
                  this server build (Phase-2 engine track pending). No history data to show —
                  this is <strong>not</strong> an empty ledger.
                </div>
              ) : (
                <ErrorState message={rowsError.message} />
              )
            ) : sorted.length === 0 ? (
              <EmptyState>
                No compatibility history recorded for <strong>{gameId}</strong> yet. Run a
                scenario against a fixture and the ledger will fill in.
              </EmptyState>
            ) : (
              <table className="table history-table">
                <thead>
                  <tr>
                    <th>recorded</th>
                    <th>fixture</th>
                    <th>candidate version</th>
                    <th>verdict</th>
                    <th>run</th>
                  </tr>
                </thead>
                <tbody>
                  {sorted.map((r, i) => {
                    const fixture = pick(r, "fixture_id", "fixture");
                    const candidate = pick(r, "candidate_version_id", "candidate_version", "version_id");
                    const verdict = pick(r, "verdict", "result");
                    const runId = pick(r, "run_id", "run");
                    const created = pick(r, "created_at", "timestamp", "recorded_at");
                    return (
                      <tr key={runId || `${fixture}-${candidate}-${created}-${i}`}>
                        <td className="muted">
                          {created ? new Date(created).toLocaleString() : "—"}
                        </td>
                        <td>{fixture || "—"}</td>
                        <td>{candidate || "—"}</td>
                        <td>{verdict ? <VerdictBadge verdict={verdict} /> : "—"}</td>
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
            )}
          </Panel>
        </>
      )}
    </div>
  );
}