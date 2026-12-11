import { ReactNode, useState } from "react";
import { api, ApiError } from "./api";

// -- badges ------------------------------------------------------------------

const VERDICT_CLASS: Record<string, string> = {
  pass: "badge green",
  passed: "badge green",
  waived: "badge yellow",
  regression: "badge red",
  regressed: "badge red",
  inconclusive: "badge gray",
  error: "badge red",
  cancelled: "badge yellow",
};

export function VerdictBadge({ verdict }: { verdict: string }) {
  return <span className={VERDICT_CLASS[verdict] || "badge gray"}>{verdict}</span>;
}

const JOB_CLASS: Record<string, string> = {
  queued: "badge gray",
  running: "badge blue",
  // "cancelling": cancellation requested (202), not yet terminal.
  cancelling: "badge yellow",
  succeeded: "badge green",
  failed: "badge red",
  cancelled: "badge yellow",
};

export function JobBadge({ status }: { status: string }) {
  return <span className={JOB_CLASS[status] || "badge gray"}>{status}</span>;
}

// -- job cancellation (Phase 2) ------------------------------------------------

/** True while a job can still be cancelled (non-terminal states). */
export function isCancellable(status: string): boolean {
  return status === "queued" || status === "running" || status === "cancelling";
}

/**
 * Cancel button for a job. POST /api/jobs/{id}/cancel → 202 (cancellation
 * requested; the job moves to "cancelling"/"cancelled") or 409 (the job can
 * no longer be cancelled — e.g. it already finished). Both outcomes are
 * surfaced honestly; nothing is claimed that the server did not confirm.
 */
export function CancelJobButton({
  jobId,
  onAccepted,
  label = "Cancel",
}: {
  jobId: string;
  /** Called after a 202 so the parent can refresh/poll job state. */
  onAccepted?: () => void;
  label?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const cancel = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await api.cancelJob(jobId);
      // The 202 body carries the outcome: "cancelling" (running job, stops at
      // its next step boundary) or "cancelled" (queued job, never runs).
      // Report exactly what the server said — never a stronger claim.
      const status = (res as { status?: unknown } | null)?.status;
      setMsg({
        ok: true,
        text:
          status === "cancelled"
            ? "Cancellation accepted — the job had not started and was cancelled."
            : "Cancellation requested — waiting for the job to stop.",
      });
      onAccepted?.();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setMsg({ ok: false, text: "This job can no longer be cancelled (it already finished)." });
      } else if (e instanceof ApiError && e.status === 404) {
        setMsg({
          ok: false,
          text: "Cancel endpoint not available in this server build (Phase-2 engine track pending).",
        });
      } else {
        setMsg({ ok: false, text: `Cancel failed: ${e instanceof Error ? e.message : String(e)}` });
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className="cancel-job">
      <button
        className="btn btn-danger"
        disabled={busy}
        onClick={cancel}
        aria-label={`${label} job ${jobId}`}
      >
        {busy ? "Cancelling…" : label}
      </button>
      {msg && (
        <span className={msg.ok ? "green cancel-msg" : "red cancel-msg"} role="status">
          {msg.text}
        </span>
      )}
    </span>
  );
}

// -- states ------------------------------------------------------------------

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <div className="muted">{label}</div>;
}

export function ErrorState({ message }: { message: string }) {
  return <div className="error-box">Error: {message}</div>;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="empty muted">{children}</div>;
}

// -- layout ------------------------------------------------------------------

export function Panel({
  title,
  actions,
  children,
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel">
      {(title || actions) && (
        <header className="panel-head">
          <h2>{title}</h2>
          <div className="panel-actions">{actions}</div>
        </header>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="stat">
      <div className="stat-value">{value}</div>
      <div className="stat-label muted">{label}</div>
    </div>
  );
}

// -- JSON --------------------------------------------------------------------

export function JsonView({ value }: { value: unknown }) {
  return <pre className="json">{JSON.stringify(value, null, 2)}</pre>;
}

// -- side-by-side diff -------------------------------------------------------

function flatten(obj: unknown, prefix = ""): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (v: unknown, p: string) => {
    if (v !== null && typeof v === "object" && !Array.isArray(v)) {
      for (const [k, val] of Object.entries(v as Record<string, unknown>)) {
        walk(val, p ? `${p}.${k}` : k);
      }
    } else if (Array.isArray(v)) {
      out[p] = JSON.stringify(v);
      v.forEach((item, i) => walk(item, `${p}[${i}]`));
      if (v.length === 0) out[p] = "[]";
    } else {
      out[p] = JSON.stringify(v);
    }
  };
  walk(obj, prefix);
  return out;
}

export function DiffView({
  baseline,
  candidate,
}: {
  baseline: Record<string, unknown>;
  candidate: Record<string, unknown>;
}) {
  const b = flatten(baseline);
  const c = flatten(candidate);
  const keys = Array.from(new Set([...Object.keys(b), ...Object.keys(c)])).sort();
  const rows = keys.map((k) => ({
    key: k,
    baseline: b[k],
    candidate: c[k],
    same: b[k] === c[k],
    missingB: !(k in b),
    missingC: !(k in c),
  }));
  const diffs = rows.filter((r) => !r.same).length;

  return (
    <div>
      <div className="muted diff-summary">
        {keys.length} fields · <strong className={diffs ? "red" : "green"}>{diffs} differing</strong>
      </div>
      <table className="diff-table">
        <thead>
          <tr>
            <th>field</th>
            <th>baseline</th>
            <th>candidate</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className={r.same ? "" : "diff-row"}>
              <td className="diff-key">{r.key}</td>
              <td className={r.missingB ? "muted" : r.same ? "" : "diff-cell"}>
                {r.missingB ? "—" : r.baseline}
              </td>
              <td className={r.missingC ? "muted" : r.same ? "" : "diff-cell"}>
                {r.missingC ? "—" : r.candidate}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}