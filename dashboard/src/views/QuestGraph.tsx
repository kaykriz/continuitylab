import { useEffect, useMemo, useState } from "react";
import {
  ReactFlow, Background, Controls,
  type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { api, RunDetailResponse } from "../api";
import { useFetch } from "../hooks";
import { Panel, Loading, ErrorState, EmptyState } from "../components";

// Capability 6 — quest dependency & progression visualisation.
//
// Data source (honest): the game track's quest observations, i.e. the
// "quests" key inside run step observations:
//   {quest_id: {title, deps: [quest_id], status: locked|available|active|done}}
// The view derives the graph from the most recent runs that actually carry
// quest observations; it never invents quests, dependencies or statuses.
// Legacy observations without title/deps (status only) still render as nodes
// with an honest "no dependency data" note.
//
// Accessibility (WAI-ARIA): the React Flow graph is a visual representation
// only; a keyboard-accessible list of every quest (status, requires, unlocks)
// is rendered alongside it and is the primary semantic surface.

interface QuestInfo {
  id: string;
  title: string;
  deps: string[];
  status: string; // normalised: locked | available | active | done | <raw>
  rawStatus: string;
}

interface QuestSource {
  runId: string;
  stepIndex: number;
  side: "candidate" | "baseline";
  quests: QuestInfo[];
  missingDeps: string[];
}

function normaliseStatus(raw: string): string {
  const s = raw.toLowerCase();
  if (s === "done" || s === "completed") return "done";
  if (s === "active") return "active";
  if (s === "available") return "available";
  if (s === "locked") return "locked";
  return raw; // unknown status: show it honestly, do not guess
}

function statusLabel(q: QuestInfo): string {
  return q.rawStatus === q.status ? q.status : `${q.status} (${q.rawStatus})`;
}

/** Extract quest observations from one run record; later steps win. */
function extractQuests(rec: RunDetailResponse): QuestSource | null {
  const steps = rec.record?.steps || [];
  let quests: Record<string, QuestInfo> = {};
  let foundAt: { stepIndex: number; side: "candidate" | "baseline" } | null = null;

  for (const step of steps) {
    for (const side of ["candidate", "baseline"] as const) {
      const obs = side === "candidate" ? step.candidate_observation : step.baseline_observation;
      const q = obs?.quests;
      if (!q || typeof q !== "object" || Array.isArray(q)) continue;
      let touched = false;
      for (const [qid, val] of Object.entries(q as Record<string, unknown>)) {
        if (!val || typeof val !== "object") continue;
        const v = val as Record<string, unknown>;
        const rawStatus = typeof v.status === "string" ? v.status : "unknown";
        quests[qid] = {
          id: qid,
          title: typeof v.title === "string" && v.title ? v.title : qid,
          deps: Array.isArray(v.deps) ? v.deps.filter((d): d is string => typeof d === "string") : [],
          status: normaliseStatus(rawStatus),
          rawStatus,
        };
        touched = true;
      }
      if (touched) foundAt = { stepIndex: step.index, side };
    }
  }

  const list = Object.values(quests).sort((a, b) => a.id.localeCompare(b.id));
  if (list.length === 0) return null;

  const known = new Set(list.map((q) => q.id));
  const missing = new Set<string>();
  for (const q of list) {
    for (const d of q.deps) if (!known.has(d)) missing.add(d);
  }

  return {
    runId: rec.run_id,
    stepIndex: foundAt?.stepIndex ?? -1,
    side: foundAt?.side ?? "candidate",
    quests: list,
    missingDeps: [...missing].sort(),
  };
}

/** Layered layout: x by dependency depth, y by id order within the layer. */
function layout(quests: QuestInfo[]): { positions: Record<string, { x: number; y: number }>; cyclic: boolean } {
  const known = new Set(quests.map((q) => q.id));
  const depth: Record<string, number> = {};
  for (const q of quests) depth[q.id] = 0;

  let changed = true;
  let iterations = 0;
  let cyclic = false;
  while (changed && iterations < 64) {
    changed = false;
    iterations += 1;
    for (const q of quests) {
      const depDepths = q.deps.filter((d) => known.has(d)).map((d) => depth[d]);
      if (depDepths.length > 0) {
        const d = 1 + Math.max(...depDepths);
        if (d > depth[q.id]) {
          depth[q.id] = d;
          changed = true;
        }
      }
    }
    if (iterations >= 64 && changed) cyclic = true;
  }

  const byDepth = new Map<number, string[]>();
  for (const q of quests) {
    const d = depth[q.id];
    if (!byDepth.has(d)) byDepth.set(d, []);
    byDepth.get(d)!.push(q.id);
  }
  const positions: Record<string, { x: number; y: number }> = {};
  for (const [d, ids] of byDepth) {
    ids.sort((a, b) => a.localeCompare(b));
    ids.forEach((id, i) => {
      positions[id] = { x: d * 300, y: i * 130 };
    });
  }
  return { positions, cyclic };
}

// -- React Flow node -----------------------------------------------------------

function QuestNode({ data }: NodeProps) {
  const d = data as unknown as { label: string; questId: string; status: string };
  return (
    <div className={`quest-node quest-status-${d.status.replace(/[^a-z]/g, "") || "unknown"}`}>
      <div className="quest-node-title">{d.label}</div>
      <div className="quest-node-id mono">{d.questId}</div>
      <span className="badge quest-node-badge">{d.status}</span>
    </div>
  );
}

const nodeTypes = { quest: QuestNode };

// -- view ----------------------------------------------------------------------

const RUNS_TO_EXAMINE = 10;

export default function QuestGraph() {
  const runs = useFetch(() => api.runs(50), []);
  const [sources, setSources] = useState<QuestSource[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [examined, setExamined] = useState(0);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  useEffect(() => {
    const list = runs.data || [];
    if (list.length === 0) {
      setSources([]);
      return;
    }
    let alive = true;
    const recent = list.slice(0, RUNS_TO_EXAMINE);
    setLoadError(null);
    Promise.allSettled(recent.map((r) => api.run(r.run_id))).then((results) => {
      if (!alive) return;
      const found: QuestSource[] = [];
      let errors = 0;
      for (const res of results) {
        if (res.status === "fulfilled") {
          const src = extractQuests(res.value);
          if (src) found.push(src);
        } else {
          errors += 1;
        }
      }
      // Most recent first (runs list is ordered created_at DESC).
      found.sort((a, b) => {
        const ra = list.findIndex((r) => r.run_id === a.runId);
        const rb = list.findIndex((r) => r.run_id === b.runId);
        return ra - rb;
      });
      setSources(found);
      setExamined(recent.length);
      setLoadError(errors > 0 ? `${errors} of ${recent.length} recent run(s) could not be read.` : null);
      if (found.length > 0) setSelectedRunId((cur) => cur ?? found[0].runId);
    });
    return () => {
      alive = false;
    };
  }, [runs.data]);

  const source = useMemo(
    () => (sources || []).find((s) => s.runId === selectedRunId) || sources?.[0] || null,
    [sources, selectedRunId]
  );

  const { nodes, edges, cyclic } = useMemo(() => {
    if (!source) return { nodes: [] as Node[], edges: [] as Edge[], cyclic: false };
    const { positions, cyclic: cyc } = layout(source.quests);
    const ns: Node[] = source.quests.map((q) => ({
      id: q.id,
      type: "quest",
      position: positions[q.id] || { x: 0, y: 0 },
      data: { label: q.title, questId: q.id, status: q.status },
    }));
    const es: Edge[] = [];
    const known = new Set(source.quests.map((q) => q.id));
    for (const q of source.quests) {
      for (const d of q.deps) {
        // Only draw edges between quests present in the observations; refs to
        // unknown quests are reported in the missingDeps note, never invented
        // as dangling edges (React Flow would not render them anyway).
        if (!known.has(d)) continue;
        es.push({
          id: `${d}->${q.id}`,
          source: d,
          target: q.id,
          animated: q.status !== "locked" && q.status !== "done",
          label: "requires",
        });
      }
    }
    return { nodes: ns, edges: es, cyclic: cyc };
  }, [source]);

  const unlocksOf = useMemo(() => {
    const map: Record<string, string[]> = {};
    if (!source) return map;
    for (const q of source.quests) {
      for (const d of q.deps) {
        if (!map[d]) map[d] = [];
        map[d].push(q.id);
      }
    }
    return map;
  }, [source]);

  if (runs.loading) return <Loading />;
  if (runs.error) return <ErrorState message={runs.error} />;

  const runCount = (runs.data || []).length;

  return (
    <div>
      <header className="page-head">
        <div>
          <h1>Quest graph</h1>
          <div className="muted">
            Quest dependency &amp; progression from recorded observations (capability 6)
          </div>
        </div>
      </header>

      {runCount === 0 ? (
        <Panel title="Quest observations">
          <EmptyState>
            No runs recorded yet. The quest graph is derived from the <span className="mono">quests</span>{" "}
            key in run observations — run a scenario first.
          </EmptyState>
        </Panel>
      ) : sources === null ? (
        <Panel title="Quest observations">
          <Loading label={`Examining the ${RUNS_TO_EXAMINE} most recent runs for quest observations…`} />
        </Panel>
      ) : sources.length === 0 ? (
        <Panel title="Quest observations">
          <EmptyState>
            No quest observations found in the {examined} most recent run(s). The graph needs the
            game&apos;s <span className="mono">quests</span> observation key
            ({"{quest_id: {"}title, deps, status{"}}"}) — the game track&apos;s quest data has not
            been recorded into runs yet. This is an honest empty state, not a rendering failure.
          </EmptyState>
          {loadError && <div className="muted">{loadError}</div>}
        </Panel>
      ) : !source ? (
        <Panel title="Quest observations">
          <EmptyState>Select a run above to visualise its quest observations.</EmptyState>
        </Panel>
      ) : (
        <>
          <Panel title="Observation source">
            <div className="form-row">
              <label>
                Run with quest observations
                <select
                  value={source.runId}
                  onChange={(e) => setSelectedRunId(e.target.value)}
                  aria-label="Run with quest observations"
                >
                  {sources.map((s) => (
                    <option key={s.runId} value={s.runId}>
                      {s.runId.slice(0, 16)}… ({s.quests.length} quest(s))
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="field-hint muted">
              Observed in run <span className="mono">{source.runId.slice(0, 16)}…</span>, step{" "}
              {source.stepIndex} ({source.side} side). Statuses are whatever the observations
              recorded — nothing is inferred.
            </div>
            {loadError && <div className="muted">{loadError}</div>}
          </Panel>

          <Panel title={`Dependency graph (${source.quests.length} quest(s))`}>
            {source.quests.every((q) => q.deps.length === 0) && (
              <div className="banner-substrate-unknown" role="status">
                No dependency data (<span className="mono">deps</span>) in these observations —
                the graph shows nodes only. Dependency edges appear once the game records them.
              </div>
            )}
            {source.missingDeps.length > 0 && (
              <div className="warn-box" role="status">
                {source.missingDeps.length} dependency reference(s) point to quests not present in
                these observations: <span className="mono">{source.missingDeps.join(", ")}</span>.
                Those edges are omitted rather than invented.
              </div>
            )}
            {cyclic && (
              <div className="warn-box" role="status">
                The recorded dependencies contain a cycle; the layered layout is approximate.
              </div>
            )}
            <div
              className="quest-graph"
              role="region"
              aria-label={`Quest dependency graph for run ${source.runId}. Visual representation only — an equivalent keyboard-accessible list follows below.`}
            >
              <ReactFlow
                nodes={nodes}
                edges={edges}
                nodeTypes={nodeTypes}
                fitView
                fitViewOptions={{ padding: 0.2 }}
                minZoom={0.3}
                maxZoom={2}
                nodesConnectable={false}
                proOptions={{ hideAttribution: false }}
              >
                <Background />
                <Controls />
              </ReactFlow>
            </div>
          </Panel>

          <Panel title="Quest list (keyboard-accessible)">
            <ul className="quest-list" role="list" aria-label="Quests with status and dependencies">
              {source.quests.map((q) => {
                const unlocks = unlocksOf[q.id] || [];
                return (
                  <li
                    key={q.id}
                    className={`quest-list-item quest-status-border-${q.status.replace(/[^a-z]/g, "") || "unknown"}`}
                    tabIndex={0}
                    aria-label={
                      `${q.title} (${q.id}): status ${statusLabel(q)}` +
                      (q.deps.length ? `, requires ${q.deps.join(", ")}` : ", no recorded dependencies") +
                      (unlocks.length ? `, unlocks ${unlocks.join(", ")}` : "")
                    }
                  >
                    <span className={`badge quest-status-badge-${q.status.replace(/[^a-z]/g, "") || "unknown"}`}>
                      {statusLabel(q)}
                    </span>{" "}
                    <strong>{q.title}</strong>{" "}
                    <span className="muted mono">({q.id})</span>
                    <div className="quest-list-meta muted">
                      {q.deps.length > 0 ? (
                        <span>requires: <span className="mono">{q.deps.join(", ")}</span></span>
                      ) : (
                        <span>no recorded dependencies</span>
                      )}
                      {unlocks.length > 0 && (
                        <span> · unlocks: <span className="mono">{unlocks.join(", ")}</span></span>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
            <div className="field-hint muted">
              Status colours: <span className="quest-status-badge-done">done</span> ·{" "}
              <span className="quest-status-badge-active">active</span> ·{" "}
              <span className="quest-status-badge-available">available</span> ·{" "}
              <span className="quest-status-badge-locked">locked</span>. Unknown statuses are shown
              as recorded.
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}