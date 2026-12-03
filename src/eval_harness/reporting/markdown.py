"""Markdown report projection (escapes untrusted text)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

from ..domain.findings import Severity
from ..domain.runs import CaseResult, RunManifest, Summary
from .target_failures import TargetFailure, format_failure

__all__ = ["escape", "render_report"]


def escape(value: str) -> str:
    """Escape Markdown/HTML-sensitive characters in untrusted text."""

    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("|", "\\|")
        .replace("`", "\\`")
        .replace("\n", " ")
    )


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.4f}"


def _profile_diagnostics(results: Sequence[CaseResult]) -> dict[str, dict[str, list[float]]]:
    diagnostics: dict[str, dict[str, list[float]]] = {}
    for result in results:
        bucket = diagnostics.setdefault(result.primary_profile.value, {})
        for finding in result.findings:
            if finding.severity is Severity.INFO and finding.score is not None:
                bucket.setdefault(finding.code, []).append(finding.score)
    return diagnostics


def _target_failure_section(failures: Mapping[str, TargetFailure]) -> list[str]:
    lines = ["", "## Target failures", ""]
    lines.append(
        f"**{len(failures)} case(s) never got a usable answer from the target.** Their scores and "
        "finding codes (for example `RETRIEVAL_MISS`) reflect the target failure, not model "
        "quality. Fix the target or credentials, then re-run."
    )
    lines.append("")
    lines.append("| Failure | Cases | Example cases |")
    lines.append("|---|---:|---|")
    grouped: dict[str, list[str]] = {}
    for case_id in sorted(failures):
        grouped.setdefault(format_failure(failures[case_id]), []).append(case_id)
    counts = Counter({key: len(value) for key, value in grouped.items()})
    for description, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        examples = ", ".join(escape(case_id) for case_id in grouped[description][:3])
        lines.append(f"| {escape(description)} | {count} | {examples} |")
    return lines


def render_report(
    manifest: RunManifest,
    summary: Summary,
    results: Sequence[CaseResult],
    target_failures: Mapping[str, TargetFailure] | None = None,
) -> str:
    lines: list[str] = []
    lines.append(f"# Evaluation run {escape(manifest.run_id)}")
    lines.append("")
    lines.append("## Provenance")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(
        f"| Dataset | {escape(manifest.dataset.name)} {escape(manifest.dataset.suite_version)} |"
    )
    lines.append(f"| Suite hash | `{escape(manifest.dataset.content_hash)}` |")
    adapter_name = escape(str(manifest.target.get("adapter", "unknown")))
    model_name = escape(str(manifest.target.get("model", "unknown")))
    lines.append(f"| Target | {adapter_name} / {model_name} |")
    lines.append(f"| Commit | `{escape(manifest.code.commit)}` (dirty={manifest.code.dirty}) |")
    lines.append(f"| Status | {escape(str(manifest.status))} |")
    if manifest.judge:
        provider = escape(str(manifest.judge.get("provider", "unknown")))
        model = escape(str(manifest.judge.get("model", "unknown")))
        lines.append(f"| Judge | {provider} / {model} |")

    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append(f"| Expected | {summary.expected} |")
    lines.append(f"| Completed | {summary.completed} |")
    lines.append(f"| Pass rate | {_fmt(summary.pass_rate)} |")
    lines.append(f"| Invariant failures | {summary.invariant_failures} |")
    lines.append(f"| Semantic reviews | {summary.semantic_reviews} |")
    lines.append(f"| p95 latency (ms) | {_fmt(summary.p95_latency_ms)} |")
    lines.append(f"| Total cost (USD) | {_fmt(summary.total_cost_usd)} |")
    lines.append(f"| Comparable | {summary.comparable} |")
    if target_failures:
        lines.extend(_target_failure_section(target_failures))

    lines.append("")
    lines.append("## Profiles")
    lines.append("")
    lines.append("| Profile | Expected | Completed | Passed | Pass rate |")
    lines.append("|---|---:|---:|---:|---:|")
    for profile in summary.profiles:
        lines.append(
            f"| {escape(profile.profile.value)} | {profile.expected} | {profile.completed} "
            f"| {profile.passed} | {_fmt(profile.pass_rate)} |"
        )

    lines.append("")
    lines.append("## Case states")
    lines.append("")
    lines.append("| State | Count |")
    lines.append("|---|---:|")
    for state, count in sorted(summary.state_counts.items()):
        lines.append(f"| {escape(state)} | {count} |")

    lines.append("")
    lines.append("## Profile diagnostics")
    lines.append("")
    diagnostics = _profile_diagnostics(results)
    if diagnostics:
        lines.append("| Profile | Metric | Mean | Samples |")
        lines.append("|---|---|---:|---:|")
        for profile_name in sorted(diagnostics):
            for code in sorted(diagnostics[profile_name]):
                scores = diagnostics[profile_name][code]
                mean = sum(scores) / len(scores)
                lines.append(
                    f"| {escape(profile_name)} | {escape(code)} | {mean:.4f} | {len(scores)} |"
                )
    else:
        lines.append("_No profile diagnostics recorded._")
    lines.append("")
    lines.append("## Cases")
    lines.append("")
    lines.append("| Case | Profile | State | First failing code |")
    lines.append("|---|---|---|---|")
    for result in results:
        failing = next((finding.code for finding in result.findings if finding.is_failure), "")
        lines.append(
            f"| {escape(result.case_id)} | {escape(result.primary_profile.value)} "
            f"| {escape(result.state.value)} | {escape(failing)} |"
        )
    lines.append("")
    return "\n".join(lines)
