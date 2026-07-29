"""PR preview and creation helpers for Harrier investigation reports."""

from __future__ import annotations

import re
from dataclasses import dataclass

from harrier_mcp.github.client import GitHubClient
from harrier_mcp.models.recommendation import Recommendation
from harrier_mcp.models.report import InvestigationReport
from harrier_mcp.models.tool_contracts import DiffSummary, PreparePrRequest, PreparePrResponse
from harrier_mcp.safety.redaction import redact


REPORT_DIR = "docs/harrier"
DEMO_LAB_REPO = ("the-platform-layer", "harrier-emr-demo-lab")
DEMO_LAB_EMR_SUBMITTER = "scripts/submit_step.sh"


def generate_pr_preview(
    report: InvestigationReport,
    request: PreparePrRequest,
) -> PreparePrResponse:
    return PRGenerator().preview(report, request)


def create_pull_request(
    report: InvestigationReport,
    request: PreparePrRequest,
    github_client: GitHubClient,
) -> PreparePrResponse:
    return PRGenerator().create(report, request, github_client)


class PRGenerator:
    """Generate safe PR previews and create allowlisted GitHub pull requests."""

    def preview(
        self,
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

        report_file = _report_file(report)
        code_patches = _machine_applicable_patches(report, recommendations, request)
        files_to_change = _files_to_change(report_file, recommendations, code_patches)
        diff_summary = _diff_summary(report_file, recommendations, code_patches)
        title = _pr_title(report)
        body = _pr_body(report, recommendations, request)

        return PreparePrResponse(
            status="prepared",
            branch=_branch_name(report.investigation_id),
            files_to_change=[redact(item) for item in files_to_change],
            diff_summary=[
                DiffSummary(file=redact(item.file), change=redact(item.change))
                for item in diff_summary
            ],
            pr_title=redact(title),
            pr_body=redact(body),
        )

    def create(
        self,
        report: InvestigationReport,
        request: PreparePrRequest,
        github_client: GitHubClient,
    ) -> PreparePrResponse:
        preview = self.preview(report, request)
        if preview.status == "blocked":
            return preview

        recommendations = _select_recommendations(report, request.recommendation_ids)
        branch = preview.branch or _branch_name(report.investigation_id)
        title = preview.pr_title or redact(_pr_title(report))
        body = redact(_pr_body(report, recommendations, request))
        files = _pr_files(
            report,
            recommendations,
            request,
            github_client,
            request.repo.base_branch,
        )

        base_sha = github_client.get_branch_sha(request.repo, request.repo.base_branch)
        github_client.create_branch(request.repo, branch, base_sha)

        committed_files = []
        for path, content in files:
            existing_sha = github_client.get_file_sha(request.repo, path, branch)
            github_client.put_file(
                request.repo,
                path,
                redact(content),
                f"chore: add Harrier investigation {report.investigation_id}",
                branch,
                existing_sha,
            )
            committed_files.append(path)

        pr_url = github_client.create_pull_request(
            request.repo,
            title,
            body,
            branch,
            request.repo.base_branch,
        )

        return PreparePrResponse(
            status="created",
            branch=branch,
            files_to_change=[redact(item) for item in committed_files],
            diff_summary=[
                DiffSummary(file=redact(path), change=_created_file_summary(path))
                for path in committed_files
            ],
            pr_title=title,
            pr_body=body,
            pr_url=redact(pr_url),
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


@dataclass(frozen=True)
class MachineApplicablePatch:
    file: str
    summary: str


def _files_to_change(
    report_file: str,
    recommendations: list[Recommendation],
    code_patches: list[MachineApplicablePatch] | None = None,
) -> list[str]:
    files = [report_file]
    files.extend(patch.file for patch in code_patches or [])
    for recommendation in recommendations:
        if recommendation.patch_hint and recommendation.patch_hint.file:
            files.append(recommendation.patch_hint.file)
    return _unique(files)


def _diff_summary(
    report_file: str,
    recommendations: list[Recommendation],
    code_patches: list[MachineApplicablePatch] | None = None,
) -> list[DiffSummary]:
    summaries = [
        DiffSummary(
            file=report_file,
            change="Add Harrier investigation summary, evidence, findings, and recommendations.",
        )
    ]
    for patch in code_patches or []:
        summaries.append(DiffSummary(file=patch.file, change=patch.summary))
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

    lines.extend(["", "### Safety", ""])
    if request.dry_run:
        lines.extend(
            [
                "- This is a dry-run preview only.",
                "- No branch, commit, pull request, database change, or infrastructure change was created.",
                "- Evidence excerpts are treated as untrusted and redacted before inclusion.",
            ]
        )
    else:
        lines.extend(
            [
                "- This PR was generated by Harrier after explicit write approval.",
                "- Harrier does not merge PRs or apply runtime AWS/database changes.",
                "- Evidence excerpts are treated as untrusted and redacted before inclusion.",
            ]
        )
    return "\n".join(lines)


def _pr_files(
    report: InvestigationReport,
    recommendations: list[Recommendation],
    request: PreparePrRequest,
    github_client: GitHubClient | None = None,
    ref: str | None = None,
) -> list[tuple[str, str]]:
    files = [(_report_file(report), _report_markdown(report, recommendations, request))]
    if any(item.patch_hint for item in recommendations):
        files.append((_patch_plan_file(report), _patch_plan_markdown(report, recommendations)))
    if github_client is not None and ref is not None:
        files.extend(_code_patch_files(report, recommendations, request, github_client, ref))
    return files


def _machine_applicable_patches(
    report: InvestigationReport,
    recommendations: list[Recommendation],
    request: PreparePrRequest,
) -> list[MachineApplicablePatch]:
    if (request.repo.owner.lower(), request.repo.name.lower()) != DEMO_LAB_REPO:
        return []
    if not _has_executor_oom_spark_memory_recommendation(report, recommendations):
        return []
    return [
        MachineApplicablePatch(
            file=DEMO_LAB_EMR_SUBMITTER,
            summary=(
                "Raise the executor_oom scenario's default executor memory to 4g and memory "
                "overhead to 1024 MB."
            ),
        )
    ]


def _code_patch_files(
    report: InvestigationReport,
    recommendations: list[Recommendation],
    request: PreparePrRequest,
    github_client: GitHubClient,
    ref: str,
) -> list[tuple[str, str]]:
    patches = _machine_applicable_patches(report, recommendations, request)
    files: list[tuple[str, str]] = []
    for patch in patches:
        source = github_client.get_file_content(
            request.repo.owner,
            request.repo.name,
            patch.file,
            ref,
        )
        if source is None:
            continue
        if patch.file == DEMO_LAB_EMR_SUBMITTER:
            patched = _patch_demo_lab_executor_oom_submitter(source)
        else:
            continue
        if patched != source:
            files.append((patch.file, patched))
    return files


def _has_executor_oom_spark_memory_recommendation(
    report: InvestigationReport,
    recommendations: list[Recommendation],
) -> bool:
    category = str(report.root_cause.get("category", "")).upper()
    if category != "EXECUTOR_OOM":
        return False
    for recommendation in recommendations:
        if recommendation.type != "SPARK_CONFIG":
            continue
        text = " ".join(
            [
                recommendation.title,
                recommendation.reason,
                *(recommendation.patch_hint.changes if recommendation.patch_hint else []),
            ]
        ).lower()
        if "executor memory" in text and "memoryoverhead" in text:
            return True
    return False


def _patch_demo_lab_executor_oom_submitter(source: str) -> str:
    executor_case = re.search(r"(?ms)^  executor_oom\).*?^    ;;\n", source)
    if executor_case is None:
        return source

    block = executor_case.group(0)
    patched = block
    patched = patched.replace(
        'executor_memory="${EXECUTOR_MEMORY:-1g}"',
        'executor_memory="${EXECUTOR_MEMORY:-4g}"',
    )
    patched = patched.replace(
        'executor_memory_overhead="${EXECUTOR_MEMORY_OVERHEAD:-384}"',
        'executor_memory_overhead="${EXECUTOR_MEMORY_OVERHEAD:-1024}"',
    )
    if patched == block:
        return source
    return source[: executor_case.start()] + patched + source[executor_case.end() :]


def _report_markdown(
    report: InvestigationReport,
    recommendations: list[Recommendation],
    request: PreparePrRequest,
) -> str:
    lines = [
        f"# Harrier Investigation {report.investigation_id}",
        "",
        _pr_body(report, recommendations, request),
        "",
        "## Stored Findings",
        "",
    ]
    if report.findings:
        for finding in report.findings:
            lines.extend(
                [
                    f"### {finding.finding_id}",
                    "",
                    f"- Category: `{finding.category}`",
                    f"- Severity: `{finding.severity}`",
                    f"- Confidence: `{finding.confidence}`",
                    f"- Affected component: `{finding.affected_component}`",
                    f"- Evidence IDs: `{', '.join(finding.evidence_ids)}`",
                    "",
                    finding.summary,
                    "",
                ]
            )
    else:
        lines.append("No findings were stored for this investigation.")
    return redact("\n".join(lines))


def _patch_plan_markdown(report: InvestigationReport, recommendations: list[Recommendation]) -> str:
    lines = [
        f"# Harrier Patch Plan {report.investigation_id}",
        "",
        "Harrier generated this patch plan from recommendation metadata. Some source files may "
        "also be modified when a recommendation maps to a machine-applicable, allowlisted edit.",
        "",
    ]
    for recommendation in recommendations:
        if recommendation.patch_hint is None:
            continue
        lines.extend(
            [
                f"## {recommendation.recommendation_id}: {recommendation.title}",
                "",
                f"- Type: `{recommendation.type}`",
                f"- Risk: `{recommendation.risk}`",
                f"- Suggested file: `{recommendation.patch_hint.file or 'repository'}`",
                "",
                "Suggested changes:",
                "",
            ]
        )
        for change in recommendation.patch_hint.changes:
            lines.append(f"- {change}")
        lines.append("")
        if _is_dag_recommendation(recommendation):
            lines.extend(
                [
                    "Airflow/MWAA DAG guidance:",
                    "",
                    "- Keep orchestration changes idempotent and parameterized through reviewed DAG code, dag_run.conf, Variables, or Connections.",
                    "- Prefer sensors, pools, max_active_runs, execution_timeout, and EMR step argument wiring over direct AWS, Spark, or database mutation from the DAG.",
                    "- Validate by triggering the DAG in a non-production MWAA/Airflow environment and confirming the Harrier context captures cluster_id, step_id, and application_id when available.",
                    "",
                ]
            )
    return redact("\n".join(lines))


def _report_file(report: InvestigationReport) -> str:
    return f"{REPORT_DIR}/{_safe_investigation_id(report.investigation_id)}.md"


def _patch_plan_file(report: InvestigationReport) -> str:
    return f"{REPORT_DIR}/{_safe_investigation_id(report.investigation_id)}-patch-plan.md"


def _created_file_summary(path: str) -> str:
    if path.endswith("-patch-plan.md"):
        return "Add Harrier-generated patch plan for selected PR-ready recommendations."
    if path == DEMO_LAB_EMR_SUBMITTER:
        return "Apply Harrier-generated executor OOM Spark memory defaults for the demo workload."
    return "Add Harrier investigation report with findings, evidence, and recommendations."


def _is_dag_recommendation(recommendation: Recommendation) -> bool:
    if recommendation.type == "DAG":
        return True
    if recommendation.patch_hint is None or recommendation.patch_hint.file is None:
        return False
    file = recommendation.patch_hint.file.lower()
    return file.startswith("dags/") or "/dags/" in file or "airflow" in file or "mwaa" in file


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
    safe_id = _safe_investigation_id(investigation_id)
    return f"harrier/{safe_id or 'investigation'}"


def _safe_investigation_id(investigation_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", investigation_id).strip("-")


def _unique(items) -> list[str]:
    seen = set()
    result = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result
