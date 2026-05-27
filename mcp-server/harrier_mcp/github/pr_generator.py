"""Dry-run PR preview generation for Harrier investigation reports."""

from __future__ import annotations

import re

from harrier_mcp.models.recommendation import Recommendation
from harrier_mcp.models.report import InvestigationReport
from harrier_mcp.models.tool_contracts import DiffSummary, PreparePrRequest, PreparePrResponse
from harrier_mcp.safety.redaction import redact


REPORT_DIR = "docs/harrier"


def generate_pr_preview(
    report: InvestigationReport,
    request: PreparePrRequest,
) -> PreparePrResponse:
    missing_ids = _missing_requested_ids(report, request.recommendation_ids)
    if missing_ids:
        return PreparePrResponse(
            status="blocked",
            reason=f"Requested recommendation_ids were not found: {', '.join(missing_ids)}.",
        )

    recommendations = _select_recommendations(report, request.recommendation_ids)
    if request.recommendation_ids and not recommendations:
        return PreparePrResponse(
            status="blocked",
            reason="None of the requested recommendation_ids were found in the investigation report.",
        )

    report_file = f"{REPORT_DIR}/{report.investigation_id}.md"
    files_to_change = _files_to_change(report_file, recommendations)
    diff_summary = _diff_summary(report_file, recommendations)
    title = _pr_title(report)
    body = _pr_body(report, recommendations, request)

    return PreparePrResponse(
        status="prepared",
        branch=_branch_name(report.investigation_id),
        files_to_change=[redact(item) for item in files_to_change],
        diff_summary=[
            DiffSummary(file=redact(item.file), change=redact(item.change)) for item in diff_summary
        ],
        pr_title=redact(title),
        pr_body=redact(body),
    )


def _select_recommendations(
    report: InvestigationReport,
    requested_ids: list[str],
) -> list[Recommendation]:
    if requested_ids:
        requested = set(requested_ids)
        return [item for item in report.recommendations if item.recommendation_id in requested]
    return [item for item in report.recommendations if item.pr_ready]


def _missing_requested_ids(report: InvestigationReport, requested_ids: list[str]) -> list[str]:
    if not requested_ids:
        return []
    available = {item.recommendation_id for item in report.recommendations}
    return [item for item in requested_ids if item not in available]


def _files_to_change(report_file: str, recommendations: list[Recommendation]) -> list[str]:
    files = [report_file]
    for recommendation in recommendations:
        if recommendation.patch_hint and recommendation.patch_hint.file:
            files.append(recommendation.patch_hint.file)
    return _unique(files)


def _diff_summary(report_file: str, recommendations: list[Recommendation]) -> list[DiffSummary]:
    summaries = [
        DiffSummary(
            file=report_file,
            change="Add Harrier investigation summary, evidence, findings, and recommendations.",
        )
    ]
    for recommendation in recommendations:
        if recommendation.patch_hint is None:
            continue
        file = recommendation.patch_hint.file or "repository"
        change = "; ".join(recommendation.patch_hint.changes)
        summaries.append(
            DiffSummary(
                file=file,
                change=change,
            )
        )
    return summaries


def _pr_title(report: InvestigationReport) -> str:
    category = str(report.root_cause.get("category", "UNKNOWN"))
    return f"chore: add Harrier investigation for {category}"


def _pr_body(
    report: InvestigationReport,
    recommendations: list[Recommendation],
    request: PreparePrRequest,
) -> str:
    evidence_by_finding = {
        finding.finding_id: finding.evidence_ids for finding in report.findings
    }
    lines = [
        "## Harrier Investigation",
        "",
        f"- Investigation: `{report.investigation_id}`",
        f"- Repository: `{request.repo.owner}/{request.repo.name}`",
        f"- Base branch: `{request.repo.base_branch}`",
        f"- Root cause: `{report.root_cause.get('category', 'UNKNOWN')}`",
        f"- Confidence: `{report.root_cause.get('confidence', 0)}`",
        "",
        "### Summary",
        "",
        report.executive_summary,
        "",
        report.technical_summary,
        "",
        "### Recommendations",
        "",
    ]

    if recommendations:
        for recommendation in recommendations:
            finding_id = _finding_id_from_recommendation(recommendation)
            evidence_ids = evidence_by_finding.get(finding_id, [])
            lines.extend(
                [
                    f"- `{recommendation.recommendation_id}` {recommendation.title}",
                    f"  - Type: `{recommendation.type}`",
                    f"  - Risk: `{recommendation.risk}`",
                    f"  - Evidence: `{', '.join(evidence_ids) if evidence_ids else 'none'}`",
                    f"  - Reason: {recommendation.reason}",
                ]
            )
    else:
        lines.append("- No PR-ready recommendation was selected; this preview adds the report only.")

    lines.extend(["", "### Validation", ""])
    lines.extend(_numbered_lines(_validation_steps(recommendations)))
    lines.extend(["", "### Rollback", ""])
    lines.extend(_numbered_lines(_rollback_steps(recommendations)))
    lines.extend(["", "### Evidence", ""])

    if report.evidence:
        for item in report.evidence[:10]:
            lines.append(f"- `{item.id}` `{item.source}` `{item.severity}`: {item.signal}")
    else:
        lines.append("- No evidence items were stored for this investigation.")

    lines.extend(
        [
            "",
            "### Safety",
            "",
            "- This is a dry-run preview only.",
            "- No branch, commit, pull request, database change, or infrastructure change was created.",
            "- Evidence excerpts are treated as untrusted and redacted before inclusion.",
        ]
    )
    return "\n".join(lines)


def _validation_steps(recommendations: list[Recommendation]) -> list[str]:
    return _unique(step for item in recommendations for step in item.validation_steps)


def _rollback_steps(recommendations: list[Recommendation]) -> list[str]:
    steps = _unique(step for item in recommendations for step in item.rollback_steps)
    if steps:
        return steps
    return ["Revert any generated report or patch-plan changes from the PR branch."]


def _numbered_lines(items: list[str]) -> list[str]:
    if not items:
        return ["1. No validation steps were generated."]
    return [f"{index}. {item}" for index, item in enumerate(items, start=1)]


def _finding_id_from_recommendation(recommendation: Recommendation) -> str:
    return recommendation.recommendation_id.split("-rec-", 1)[0]


def _branch_name(investigation_id: str) -> str:
    safe_id = re.sub(r"[^a-zA-Z0-9._-]+", "-", investigation_id).strip("-")
    return f"harrier/{safe_id or 'investigation'}"


def _unique(items) -> list[str]:
    seen = set()
    result = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result
