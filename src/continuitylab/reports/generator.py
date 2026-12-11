"""Report generation: Markdown, JSON and self-contained HTML reports plus
export bundles for regression evidence.

Reports are generated from persisted :class:`RunRecord` data only — never from
live state — so they are reproducible artifacts.
"""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from ..core.models import RunRecord

VERDICT_LABELS = {
    "pass": ("PASS", "#1a7f37"),
    "regression": ("REGRESSION DETECTED", "#b91c1c"),
    "waived": ("PASS (WAIVED CHANGES)", "#92400e"),
    "inconclusive": ("INCONCLUSIVE", "#6b7280"),
    "error": ("ERROR", "#b91c1c"),
    "cancelled": ("CANCELLED", "#6b7280"),
}

STATUS_LABELS = {
    "pass": ("pass", "#1a7f37"),
    "violated": ("violated", "#b91c1c"),
    "waived": ("waived", "#92400e"),
    "not_applicable": ("n/a", "#6b7280"),
}


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def generate_json(record: RunRecord, *, project_name: str = "") -> dict[str, Any]:
    data = record.model_dump(mode="json")
    data["project_name"] = project_name
    data["tool"] = "ContinuityLab"
    return data


def generate_markdown(record: RunRecord, *, project_name: str = "") -> str:
    label, _ = VERDICT_LABELS.get(record.verdict, (record.verdict, "#000"))
    lines: list[str] = []
    lines.append(f"# Compatibility report — {label}")
    lines.append("")
    if project_name:
        lines.append(f"**Project:** {project_name}  ")
    lines.append(f"**Scenario:** `{record.scenario_id}`  ")
    lines.append(
        f"**Versions:** `{record.baseline_version_id}` (baseline) → "
        f"`{record.candidate_version_id}` (candidate)  "
    )
    lines.append(f"**Fixture:** `{record.fixture_id}` (sha256 `{record.fixture_hash[:16]}…`)  ")
    lines.append(f"**Run:** `{record.run_id}` at {record.created_at}  ")
    lines.append(f"**Tool version:** {record.tool_version}  ")
    lines.append(f"**Reproducibility hash:** `{record.reproducibility_hash()}`")
    lines.append("")
    if record.summary:
        lines.append(f"**Summary:** {record.summary}")
        lines.append("")

    # Contract results
    if record.contract_results:
        lines.append("## Contract results")
        lines.append("")
        for result in record.contract_results:
            lines.append(f"### {result['contract_id']} — `{result['overall']}`")
            lines.append("")
            lines.append("| Rule | Kind | Severity | Status | Details |")
            lines.append("|---|---|---|---|---|")
            for v in result["verdicts"]:
                details = "; ".join(v.get("details", [])) or "—"
                binding = f" (binding: `{json.dumps(v['binding'], sort_keys=True)}`)" if v.get("binding") else ""
                waiver = f" — waived by `{v['waiver_id']}`" if v.get("waiver_id") else ""
                lines.append(
                    f"| `{v['rule_id']}` | {v['kind']} | {v['severity']} | "
                    f"**{v['status']}**{waiver} | {_md_escape(details)}{binding} |"
                )
            lines.append("")

    # First divergence
    if record.first_divergence:
        d = record.first_divergence
        lines.append("## First meaningful divergence")
        lines.append("")
        lines.append(
            f"- **Step:** {d['step_index']} (action `{d['action_id']}`)  "
        )
        lines.append(f"- **Reason:** {d['reason']}  ")
        lines.append(f"- **Detail:** {d.get('detail', '')}  ")
        lines.append(
            f"- **State hashes:** baseline `{d.get('baseline_state_hash', '')[:16]}…` vs "
            f"candidate `{d.get('candidate_state_hash', '')[:16]}…`"
        )
        lines.append("")

    # Steps
    if record.steps:
        lines.append("## Action steps")
        lines.append("")
        lines.append("| # | Action | Baseline hash | Candidate hash | Diverged | Errors |")
        lines.append("|---|---|---|---|---|---|")
        for s in record.steps:
            errors = []
            if s.baseline_error:
                errors.append(f"baseline: {s.baseline_error}")
            if s.candidate_error:
                errors.append(f"candidate: {s.candidate_error}")
            lines.append(
                f"| {s.index} | `{s.action.action_id}` | "
                f"`{(s.baseline_state_hash or '')[:12]}…` | "
                f"`{(s.candidate_state_hash or '')[:12]}…` | "
                f"{'yes' if s.diverged else 'no'} | "
                f"{_md_escape('; '.join(errors)) or '—'} |"
            )
        lines.append("")

    # Save/reload
    save_reload = record.reproducibility.get("save_reload")
    if save_reload:
        lines.append("## Save/reload consistency")
        lines.append("")
        for side, outcome in save_reload.items():
            lines.append(f"- **{side}:** {outcome.get('status')} — {outcome.get('error', '')}")
        lines.append("")

    # Migration
    migration = record.reproducibility.get("migration")
    if migration:
        lines.append("## Save migration (candidate)")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(migration, indent=2, default=str))
        lines.append("```")
        lines.append("")

    # Minimised reproduction
    minimisation = record.reproducibility.get("minimisation")
    if minimisation:
        lines.append("## Minimised reproduction")
        lines.append("")
        seq = minimisation.get("minimised_sequence", [])
        ids = " → ".join(a.get("action_id", "?") for a in seq)
        lines.append(f"**Sequence:** {ids or '(empty)'}")
        lines.append("")
        lines.append(f"*{minimisation.get('label', '')}* — "
                     f"reproduced: {'yes' if minimisation.get('reproduced') else 'no'}, "
                     f"fresh-run validations: {minimisation.get('runs_performed', '?')}, "
                     f"dependency-invalid candidates skipped: "
                     f"{minimisation.get('invalid_candidates', 0)}.")
        lines.append("")

    lines.append("---")
    lines.append(
        "*Generated by ContinuityLab. Verdicts reflect declared behavioural "
        "contracts at report time; waived changes were explicitly approved. "
        "See `docs/BEHAVIOUR_CONTRACTS.md` for contract semantics.*"
    )
    return "\n".join(lines) + "\n"


def _md_escape(text: str) -> str:
    # Markdown tables are served as text/plain artefacts (not rendered by the
    # API), but users paste them into Markdown renderers; escape the characters
    # that would alter structure or inject formatting. Backslash first.
    for ch in ("\\", "|", "`", "*", "_", "[", "]"):
        text = text.replace(ch, "\\" + ch)
    return text.replace("\n", " ")


def generate_html(
    record: RunRecord,
    *,
    project_name: str = "",
    waiver_records: dict[str, dict[str, dict[str, Any]]] | None = None,
    matrix_summary: dict[str, Any] | None = None,
) -> str:
    """Self-contained single-file HTML report (capability 10).

    Everything — styles, markup and the small amount of interactivity — is
    embedded; the document never fetches external resources (no CDNs, no
    fonts, no images), so it renders identically offline and from ``file://``.
    Prior art: pytest-html's ``--self-contained-html`` approach (inlining);
    no code is copied from any AGPL-licensed tool.

    ``waiver_records`` (contract_id → waiver_id → structured waiver dump) and
    ``matrix_summary`` (matrix record or summary dict) are optional read-time
    joins supplied by the caller; when absent the report says so honestly
    rather than inventing records.
    """
    label, color = VERDICT_LABELS.get(record.verdict, (record.verdict, "#000"))
    parts: list[str] = []
    parts.append("<!DOCTYPE html>")
    parts.append('<html lang="en"><head><meta charset="utf-8">')
    parts.append("<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">")
    parts.append(f"<title>ContinuityLab report — {esc(record.run_id)}</title>")
    parts.append("<style>")
    parts.append("""
    :root { color-scheme: light dark; }
    body { font-family: system-ui, -apple-system, sans-serif; margin: 0; background: #f6f7f9; color: #1a1d23; }
    .wrap { max-width: 960px; margin: 0 auto; padding: 24px 16px 64px; }
    h1 { font-size: 1.5rem; margin: 0 0 4px; }
    h2 { font-size: 1.1rem; margin: 28px 0 8px; border-bottom: 1px solid #d7dbe0; padding-bottom: 4px; }
    .banner { padding: 14px 18px; border-radius: 10px; color: #fff; font-weight: 700; font-size: 1.15rem; margin: 12px 0 20px; }
    .meta { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 8px 24px; font-size: 0.9rem; color: #3d434d; }
    .meta code { font-size: 0.85rem; }
    table { border-collapse: collapse; width: 100%; font-size: 0.88rem; margin: 8px 0; }
    th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #e3e6ea; vertical-align: top; }
    th { color: #57606a; font-weight: 600; }
    .pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; color: #fff; }
    .detail { color: #57606a; font-size: 0.85rem; }
    pre { background: #eef0f3; padding: 10px; border-radius: 8px; overflow-x: auto; font-size: 0.82rem; }
    footer { margin-top: 40px; font-size: 0.8rem; color: #6b7280; }
    details { margin: 8px 0; }
    summary { cursor: pointer; font-weight: 600; }
    .toolbar { margin: 8px 0 16px; }
    .toolbar button { font: inherit; font-size: 0.82rem; padding: 4px 12px; margin-right: 8px;
      border: 1px solid #c3c9d1; border-radius: 6px; background: #fff; cursor: pointer; }
    .matrix-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; margin: 8px 0; }
    .matrix-cell { border: 1px solid #d7dbe0; border-radius: 8px; padding: 8px 10px; font-size: 0.85rem; }
    .matrix-cell strong { display: block; font-size: 1.2rem; }
    .warn { color: #92400e; }
    @media (prefers-color-scheme: dark) {
      body { background: #14161a; color: #e6e8eb; }
      h2 { border-color: #2d3138; }
      th, td { border-color: #262a30; }
      pre { background: #1e2126; }
      .meta { color: #aab2bd; }
      .detail { color: #9aa3ae; }
      .toolbar button { background: #1e2126; border-color: #2d3138; color: #e6e8eb; }
      .matrix-cell { border-color: #2d3138; }
    }
    @media print {
      .toolbar { display: none; }
      body { background: #fff; color: #000; }
    }
    """)
    parts.append("</style></head><body><div class=\"wrap\">")
    parts.append(f"<h1>Compatibility report — {esc(record.scenario_id)}</h1>")
    parts.append(
        "<div class=\"toolbar\">"
        "<button type=\"button\" onclick=\"window.print()\">Print</button>"
        "<button type=\"button\" onclick=\"clToggleAll(true)\">Expand all</button>"
        "<button type=\"button\" onclick=\"clToggleAll(false)\">Collapse all</button>"
        "</div>"
    )
    parts.append(
        f"<div class=\"banner\" style=\"background:{color}\">{esc(label)}</div>"
    )
    parts.append("<div class=\"meta\">")
    if project_name:
        parts.append(f"<div><strong>Project:</strong> {esc(project_name)}</div>")
    parts.append(f"<div><strong>Run:</strong> <code>{esc(record.run_id)}</code></div>")
    parts.append(f"<div><strong>Created:</strong> {esc(record.created_at)}</div>")
    parts.append(
        f"<div><strong>Versions:</strong> <code>{esc(record.baseline_version_id)}</code> → "
        f"<code>{esc(record.candidate_version_id)}</code></div>"
    )
    parts.append(
        f"<div><strong>Fixture:</strong> <code>{esc(record.fixture_id)}</code> "
        f"(sha256 <code>{esc(record.fixture_hash[:16])}…</code>)</div>"
    )
    parts.append(f"<div><strong>Tool:</strong> ContinuityLab {esc(record.tool_version)}</div>")
    parts.append(
        f"<div><strong>Reproducibility hash:</strong> <code>{esc(record.reproducibility_hash())}</code></div>"
    )
    parts.append("</div>")
    if record.summary:
        parts.append(f"<p><strong>Summary:</strong> {esc(record.summary)}</p>")

    if record.contract_results:
        parts.append("<h2>Contract results</h2>")
        for result in record.contract_results:
            parts.append(f"<h3 style=\"margin:16px 0 4px\">{esc(result['contract_id'])}</h3>")
            parts.append("<table><thead><tr><th>Rule</th><th>Kind</th><th>Severity</th>"
                         "<th>Status</th><th>Details</th></tr></thead><tbody>")
            for v in result["verdicts"]:
                status_label, status_color = STATUS_LABELS.get(
                    v["status"], (v["status"], "#000")
                )
                details = "<br>".join(esc(d) for d in v.get("details", [])) or "—"
                if v.get("binding"):
                    details += f"<br><span class=\"detail\">binding: {esc(json.dumps(v['binding'], sort_keys=True))}</span>"
                if v.get("waiver_id"):
                    details += f"<br><span class=\"detail\">waived by {esc(v['waiver_id'])}</span>"
                parts.append(
                    f"<tr><td><code>{esc(v['rule_id'])}</code></td><td>{esc(v['kind'])}</td>"
                    f"<td>{esc(v['severity'])}</td>"
                    f"<td><span class=\"pill\" style=\"background:{status_color}\">{esc(status_label)}</span></td>"
                    f"<td class=\"detail\">{details}</td></tr>"
                )
            parts.append("</tbody></table>")

    if record.first_divergence:
        d = record.first_divergence
        parts.append("<h2>First meaningful divergence</h2>")
        parts.append(
            f"<p>Step <strong>{esc(d['step_index'])}</strong> (action "
            f"<code>{esc(d['action_id'])}</code>) — reason: <strong>{esc(d['reason'])}</strong>.<br>"
            f"<span class=\"detail\">{esc(d.get('detail', ''))}</span></p>"
        )

    if record.steps:
        parts.append("<h2>Action steps</h2>")
        parts.append("<table><thead><tr><th>#</th><th>Action</th><th>Baseline hash</th>"
                     "<th>Candidate hash</th><th>Diverged</th><th>Errors</th></tr></thead><tbody>")
        for s in record.steps:
            errors = []
            if s.baseline_error:
                errors.append(f"baseline: {s.baseline_error}")
            if s.candidate_error:
                errors.append(f"candidate: {s.candidate_error}")
            parts.append(
                f"<tr><td>{esc(s.index)}</td><td><code>{esc(s.action.action_id)}</code></td>"
                f"<td><code>{esc((s.baseline_state_hash or '')[:12])}…</code></td>"
                f"<td><code>{esc((s.candidate_state_hash or '')[:12])}…</code></td>"
                f"<td>{'yes' if s.diverged else 'no'}</td>"
                f"<td class=\"detail\">{esc('; '.join(errors)) or '—'}</td></tr>"
            )
        parts.append("</tbody></table>")

    save_reload = record.reproducibility.get("save_reload")
    if save_reload:
        parts.append("<h2>Save/reload consistency</h2><ul>")
        for side, outcome in save_reload.items():
            parts.append(
                f"<li><strong>{esc(side)}:</strong> {esc(outcome.get('status'))} "
                f"<span class=\"detail\">{esc(outcome.get('error', ''))}</span></li>"
            )
        parts.append("</ul>")

    migration = record.reproducibility.get("migration")
    if migration:
        parts.append("<h2>Save migration (candidate)</h2>")
        parts.append(f"<pre>{esc(json.dumps(migration, indent=2, default=str))}</pre>")

    minimisation = record.reproducibility.get("minimisation")
    if minimisation:
        seq = minimisation.get("minimised_sequence", [])
        ids = " → ".join(a.get("action_id", "?") for a in seq) or "(empty)"
        parts.append("<h2>Minimised reproduction</h2>")
        parts.append(f"<p><strong>Sequence:</strong> {esc(ids)}</p>")
        parts.append(
            f"<p class=\"detail\"><em>{esc(minimisation.get('label', ''))}</em> — "
            f"reproduced: {'yes' if minimisation.get('reproduced') else 'no'}, "
            f"fresh-run validations: {esc(minimisation.get('runs_performed', '?'))}, "
            f"dependency-invalid candidates skipped: "
            f"{esc(minimisation.get('invalid_candidates', 0))}.</p>"
        )

    # Waiver records (read-time join; honest "record unavailable" fallback).
    waived_ids = [
        (result.get("contract_id"), v.get("waiver_id"))
        for result in record.contract_results
        for v in result.get("verdicts", [])
        if v.get("waiver_id")
    ]
    if waived_ids:
        parts.append("<h2>Waiver records</h2>")
        parts.append(
            "<p class=\"detail\">Structured waiver records are joined from the current "
            "contract files at report time; the run-time justification always remains in "
            "the verdict details above.</p>"
        )
        for contract_id, waiver_id in waived_ids:
            waiver = (waiver_records or {}).get(contract_id, {}).get(waiver_id)
            parts.append("<details><summary>")
            parts.append(
                f"<code>{esc(contract_id)}</code> / <code>{esc(waiver_id)}</code>"
            )
            parts.append("</summary>")
            if waiver is None:
                parts.append(
                    "<p class=\"warn\">Record unavailable: the waiver was not found in "
                    "the current contract files (the file may have been edited or removed "
                    "since the run). The run-time justification is preserved in the "
                    "verdict details above.</p>"
                )
            else:
                parts.append("<table><tbody>")
                parts.append(
                    f"<tr><th>Approved by</th><td>{esc(waiver.get('approved_by', '?'))}</td></tr>"
                )
                parts.append(
                    f"<tr><th>Approval date</th><td>{esc(waiver.get('date', '?'))}</td></tr>"
                )
                parts.append(
                    f"<tr><th>Expires</th><td>{esc(waiver.get('expires') or 'never')}</td></tr>"
                )
                parts.append(
                    f"<tr><th>Rule</th><td><code>{esc(waiver.get('rule_id', '?'))}</code></td></tr>"
                )
                parts.append(
                    f"<tr><th>Justification</th><td>{esc(waiver.get('justification', ''))}</td></tr>"
                )
                scope = waiver.get("scope")
                if scope:
                    parts.append(
                        f"<tr><th>Scope</th><td>{esc(json.dumps(scope, sort_keys=True))}</td></tr>"
                    )
                parts.append("</tbody></table>")
            parts.append("</details>")

    # Determinism substrate verdict (capability 9), when recorded on the run.
    determinism = record.reproducibility.get("determinism")
    if determinism:
        det_ok = determinism.get("deterministic")
        repeats = determinism.get("repeats", "?")
        parts.append("<h2>Determinism substrate</h2>")
        parts.append(
            f"<p>Verdict: <strong>{esc(determinism.get('verdict', '?'))}</strong> "
            f"({esc(repeats)} repeats of "
            f"<code>{esc(determinism.get('version_id', '?'))}</code> against fixture "
            f"<code>{esc(determinism.get('fixture_id', '?'))}</code>).</p>"
        )
        if not det_ok:
            unstable = determinism.get("unstable_paths") or []
            parts.append(
                f"<p class=\"warn\">Unstable observation paths: {len(unstable)}"
                + (" (report truncated)" if determinism.get("truncated") else "")
                + ".</p>"
            )
            if unstable:
                parts.append(
                    "<table><thead><tr><th>Path</th><th>Per-repeat hashes</th>"
                    "</tr></thead><tbody>"
                )
                for entry in unstable[:50]:
                    hashes = ", ".join(
                        f"<code>{esc((h or '∅')[:12])}…</code>" for h in entry.get("hashes", [])
                    )
                    parts.append(
                        f"<tr><td><code>{esc(entry.get('path', '?'))}</code></td>"
                        f"<td class=\"detail\">{hashes}</td></tr>"
                    )
                parts.append("</tbody></table>")
            parts.append(
                "<p class=\"detail\">A non-deterministic substrate means this run's "
                "verdicts carry reduced confidence; matrix runs refuse pass/fail on "
                "unstable substrate.</p>"
            )
        else:
            parts.append(
                "<p class=\"detail\">Repeated observations were byte-identical under "
                "canonicalisation; this establishes reproducibility under the observed "
                "conditions, not a proof of determinism.</p>"
            )

    # Matrix summary (capability 7), when this report is generated for a matrix cell.
    if matrix_summary:
        parts.append("<h2>Matrix summary</h2>")
        summary = matrix_summary.get("summary", matrix_summary)
        parts.append("<div class=\"matrix-grid\">")
        for key, label_text in (
            ("passed", "Passed"), ("waived", "Waived"),
            ("regressed", "Regressed"), ("inconclusive", "Inconclusive"),
        ):
            parts.append(
                f"<div class=\"matrix-cell\"><strong>{esc(summary.get(key, 0))}</strong>"
                f"{esc(label_text)}</div>"
            )
        parts.append("</div>")
        if matrix_summary.get("matrix_id"):
            parts.append(
                f"<p class=\"detail\">Matrix <code>{esc(matrix_summary['matrix_id'])}</code>"
                f" — scenario <code>{esc(matrix_summary.get('scenario_id', '?'))}</code>, "
                f"<code>{esc(matrix_summary.get('baseline_version_id', '?'))}</code> → "
                f"<code>{esc(matrix_summary.get('candidate_version_id', '?'))}</code>, "
                f"substrate deterministic: "
                f"{esc(matrix_summary.get('deterministic_substrate'))}.</p>"
            )
        errors = matrix_summary.get("errors") or []
        if errors:
            parts.append(
                "<p class=\"warn\">Cell errors preserved (never aggregated away):</p><ul>"
            )
            for err in errors:
                parts.append(
                    f"<li><code>{esc(err.get('fixture_id', '?'))}</code>: "
                    f"{esc(err.get('error', ''))}</li>"
                )
            parts.append("</ul>")

    parts.append(
        "<footer>Generated by ContinuityLab. Verdicts reflect declared behavioural "
        "contracts at report time; waived changes were explicitly approved. "
        "This report is fully self-contained: no external resources are fetched.</footer>"
    )
    parts.append(
        "<script>"
        "function clToggleAll(open){document.querySelectorAll('details')"
        ".forEach(function(d){d.open=open;});}"
        "</script>"
    )
    parts.append("</div></body></html>")
    return "\n".join(parts)


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def write_reports(
    record: RunRecord,
    output_dir: Path,
    *,
    project_name: str = "",
    waiver_records: dict[str, dict[str, dict[str, Any]]] | None = None,
    matrix_summary: dict[str, Any] | None = None,
) -> dict[str, Path]:
    """Write markdown + json + html reports; returns path mapping."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "markdown": output_dir / f"{record.run_id}.report.md",
        "json": output_dir / f"{record.run_id}.report.json",
        "html": output_dir / f"{record.run_id}.report.html",
    }
    paths["markdown"].write_text(generate_markdown(record, project_name=project_name), encoding="utf-8")
    paths["json"].write_text(
        json.dumps(generate_json(record, project_name=project_name), indent=2, default=str),
        encoding="utf-8",
    )
    paths["html"].write_text(
        generate_html(
            record,
            project_name=project_name,
            waiver_records=waiver_records,
            matrix_summary=matrix_summary,
        ),
        encoding="utf-8",
    )
    return paths