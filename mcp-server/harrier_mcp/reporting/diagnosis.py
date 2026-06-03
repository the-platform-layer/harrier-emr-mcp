from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.report import (
    INITIAL_TRIAGE_NOTICE,
    DiagnosisArea,
    DiagnosisAreaSummary,
    DiagnosisCheck,
    DiagnosisConfidence,
    DiagnosisReport,
    DiagnosisStatus,
    DiagnosisUnknown,
    DiagnosisUnknownReason,
    EvidenceCard,
    LogExcerpt,
    VisualCheckNode,
)


MAX_LOG_EXCERPTS = 5
MAX_LOG_EXCERPT_LINES = 8
MAX_LOG_EXCERPT_LINE_CHARS = 240

FindingStatus = Literal["ISSUE", "WARN"]


@dataclass(frozen=True)
class CheckDefinition:
    check_id: str
    name: str
    area: DiagnosisArea
    confirmation_hint: str


@dataclass(frozen=True)
class FindingTarget:
    check_id: str
    status: FindingStatus = "ISSUE"


@dataclass(frozen=True)
class UnknownAreaGroup:
    area: str
    items: list[DiagnosisUnknown]


CHECK_DEFINITIONS: dict[str, tuple[CheckDefinition, ...]] = {
    "emr_ec2": (
        CheckDefinition("infra.iam", "IAM role", DiagnosisArea.INFRASTRUCTURE, "Check the EMR EC2 instance profile and step execution permissions."),
        CheckDefinition("infra.s3_access", "S3 access", DiagnosisArea.INFRASTRUCTURE, "Inspect S3 bucket and prefix permissions for the EMR role."),
        CheckDefinition("infra.kms", "KMS access", DiagnosisArea.INFRASTRUCTURE, "Verify KMS key policy and IAM permissions for encrypted inputs or outputs."),
        CheckDefinition("infra.cluster_capacity", "Cluster capacity", DiagnosisArea.INFRASTRUCTURE, "Review YARN pending containers and cluster resource availability."),
        CheckDefinition("infra.storage", "HDFS/local storage", DiagnosisArea.INFRASTRUCTURE, "Check node local disks, HDFS capacity, and shuffle spill locations."),
        CheckDefinition("infra.bootstrap", "Bootstrap actions", DiagnosisArea.INFRASTRUCTURE, "Inspect EMR bootstrap action logs and exit codes."),
        CheckDefinition("data.input_path", "Input path", DiagnosisArea.DATA, "Verify the referenced S3/table input exists for this run."),
        CheckDefinition("data.records", "Input records/schema", DiagnosisArea.DATA, "Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence."),
        CheckDefinition("data.sql", "SQL/database path", DiagnosisArea.DATA, "Review SQL, JDBC, metastore, and database-side diagnostics."),
        CheckDefinition("data.output_path", "Output path", DiagnosisArea.DATA, "Check whether the output path already exists or is blocked."),
        CheckDefinition("spark.driver", "Driver", DiagnosisArea.SPARK_RUNTIME, "Review driver logs, exit reason, and Spark application events."),
        CheckDefinition("spark.resource_manager", "ResourceManager / YARN", DiagnosisArea.SPARK_RUNTIME, "Check YARN application state, container allocation, and queue pressure."),
        CheckDefinition("spark.executors", "Executors", DiagnosisArea.SPARK_RUNTIME, "Review executor logs, lost executor events, and task retry patterns."),
        CheckDefinition("spark.shuffle", "Shuffle", DiagnosisArea.SPARK_RUNTIME, "Inspect shuffle spill, fetch failure, skew, and failed stage evidence."),
        CheckDefinition("spark.memory", "Memory", DiagnosisArea.SPARK_RUNTIME, "Check driver/executor OOM, memory overhead, and GC pressure."),
        CheckDefinition("spark.dependencies", "Dependencies", DiagnosisArea.SPARK_RUNTIME, "Review Python modules, JARs, and classpath compatibility."),
        CheckDefinition("spark.python_worker", "Python worker", DiagnosisArea.SPARK_RUNTIME, "Inspect PySpark worker and UDF exception evidence."),
        CheckDefinition("observability.logs", "Driver/executor logs", DiagnosisArea.OBSERVABILITY, "Collect driver, executor, controller, and YARN container logs."),
        CheckDefinition("observability.metrics", "CloudWatch metrics", DiagnosisArea.OBSERVABILITY, "Collect CloudWatch metrics for the failure window."),
        CheckDefinition("configuration.spark_config", "Spark configuration", DiagnosisArea.CONFIGURATION, "Review Spark memory, shuffle, retry, and AQE configuration."),
    ),
    "emr_serverless": (
        CheckDefinition("infra.execution_role", "Execution role / S3 access", DiagnosisArea.INFRASTRUCTURE, "Inspect the EMR Serverless job execution role and S3/KMS permissions."),
        CheckDefinition("infra.application", "Serverless application", DiagnosisArea.INFRASTRUCTURE, "Describe the EMR Serverless application and state details."),
        CheckDefinition("infra.job_run", "Serverless job run", DiagnosisArea.INFRASTRUCTURE, "Describe the EMR Serverless job run and attempt state."),
        CheckDefinition("data.input_path", "Input path", DiagnosisArea.DATA, "Verify the referenced S3/table input exists for this run."),
        CheckDefinition("data.records", "Input records/schema", DiagnosisArea.DATA, "Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence."),
        CheckDefinition("data.sql", "SQL/database path", DiagnosisArea.DATA, "Review SQL, JDBC, metastore, and database-side diagnostics."),
        CheckDefinition("data.output_path", "Output path", DiagnosisArea.DATA, "Check whether the output path already exists or is blocked."),
        CheckDefinition("spark.driver_worker", "Driver worker", DiagnosisArea.SPARK_RUNTIME, "Review EMR Serverless Spark driver logs and worker state."),
        CheckDefinition("spark.executor_workers", "Executor workers", DiagnosisArea.SPARK_RUNTIME, "Review executor worker logs, retries, and resource pressure."),
        CheckDefinition("spark.shuffle", "Shuffle", DiagnosisArea.SPARK_RUNTIME, "Inspect shuffle spill, fetch failure, skew, and failed stage evidence."),
        CheckDefinition("spark.memory", "Memory", DiagnosisArea.SPARK_RUNTIME, "Check driver/executor OOM and worker memory limits."),
        CheckDefinition("spark.dependencies", "Dependencies", DiagnosisArea.SPARK_RUNTIME, "Review Python modules, JARs, and classpath compatibility."),
        CheckDefinition("observability.s3_logs", "S3 logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR Serverless S3 monitoring logs are enabled and readable."),
        CheckDefinition("observability.cloudwatch_logs", "CloudWatch logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR Serverless CloudWatch logs are enabled and readable."),
        CheckDefinition("observability.metrics", "Serverless metrics", DiagnosisArea.OBSERVABILITY, "Collect EMR Serverless CloudWatch metrics for the failure window."),
        CheckDefinition("configuration.worker_sizing", "Worker sizing", DiagnosisArea.CONFIGURATION, "Review driver/executor worker CPU and memory sizing."),
        CheckDefinition("configuration.monitoring", "Monitoring configuration", DiagnosisArea.CONFIGURATION, "Review S3 and CloudWatch monitoring configuration."),
    ),
    "emr_eks": (
        CheckDefinition("infra.execution_role_irsa", "Execution role / IRSA", DiagnosisArea.INFRASTRUCTURE, "Inspect the EMR on EKS execution role, IRSA, S3, and KMS permissions."),
        CheckDefinition("infra.virtual_cluster", "Virtual cluster", DiagnosisArea.INFRASTRUCTURE, "Describe the EMR Containers virtual cluster and state."),
        CheckDefinition("data.input_path", "Input path", DiagnosisArea.DATA, "Verify the referenced S3/table input exists for this run."),
        CheckDefinition("data.records", "Input records/schema", DiagnosisArea.DATA, "Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence."),
        CheckDefinition("data.sql", "SQL/database path", DiagnosisArea.DATA, "Review SQL, JDBC, metastore, and database-side diagnostics."),
        CheckDefinition("data.output_path", "Output path", DiagnosisArea.DATA, "Check whether the output path already exists or is blocked."),
        CheckDefinition("kubernetes.namespace", "Namespace", DiagnosisArea.KUBERNETES, "Confirm the namespace exists and is usable by EMR on EKS."),
        CheckDefinition("kubernetes.driver_pod", "Driver pod", DiagnosisArea.KUBERNETES, "Inspect driver pod phase, container status, and termination reason."),
        CheckDefinition("kubernetes.executor_pods", "Executor pods", DiagnosisArea.KUBERNETES, "Inspect executor pod phase, restarts, evictions, and termination reasons."),
        CheckDefinition("kubernetes.image_pull", "Image pull", DiagnosisArea.KUBERNETES, "Inspect pod waiting reasons such as ImagePullBackOff or ErrImagePull."),
        CheckDefinition("kubernetes.scheduling", "Scheduling", DiagnosisArea.KUBERNETES, "Inspect pending pods, unschedulable reasons, and node resource pressure."),
        CheckDefinition("kubernetes.evictions", "Evictions", DiagnosisArea.KUBERNETES, "Inspect pod eviction reasons and node pressure signals."),
        CheckDefinition("spark.driver", "Driver", DiagnosisArea.SPARK_RUNTIME, "Review Spark driver logs and driver pod evidence."),
        CheckDefinition("spark.executors", "Executors", DiagnosisArea.SPARK_RUNTIME, "Review executor logs, lost executor events, and pod lifecycle evidence."),
        CheckDefinition("spark.shuffle", "Shuffle", DiagnosisArea.SPARK_RUNTIME, "Inspect shuffle spill, fetch failure, skew, and failed stage evidence."),
        CheckDefinition("spark.memory", "Memory", DiagnosisArea.SPARK_RUNTIME, "Check Spark OOM and Kubernetes OOMKilled evidence."),
        CheckDefinition("spark.dependencies", "Dependencies", DiagnosisArea.SPARK_RUNTIME, "Review Python modules, JARs, images, and classpath compatibility."),
        CheckDefinition("observability.s3_logs", "S3 logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR on EKS S3 monitoring logs are enabled and readable."),
        CheckDefinition("observability.cloudwatch_logs", "CloudWatch logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR on EKS CloudWatch logs are enabled and readable."),
        CheckDefinition("observability.kubernetes_access", "Kubernetes access", DiagnosisArea.OBSERVABILITY, "Confirm read-only Kubernetes pod diagnostics are available."),
        CheckDefinition("observability.metrics", "EKS/Spark metrics", DiagnosisArea.OBSERVABILITY, "Collect runtime metrics for the EMR on EKS job window when available."),
        CheckDefinition("configuration.pod_template_resources", "Pod template/resources", DiagnosisArea.CONFIGURATION, "Review pod template, requests, limits, and executor resources."),
        CheckDefinition("configuration.spark_config", "Spark configuration", DiagnosisArea.CONFIGURATION, "Review Spark memory, shuffle, retry, and AQE configuration."),
    ),
}


def build_diagnosis_report(
    *,
    runtime: str,
    findings: list[Finding],
    evidence: list[EvidenceItem],
    warnings: list[str],
    root_cause_category: str | None = None,
    root_cause_confidence: float | None = None,
) -> DiagnosisReport:
    definitions = CHECK_DEFINITIONS.get(runtime, CHECK_DEFINITIONS["emr_ec2"])
    checks = {
        definition.check_id: DiagnosisCheck(
            check_id=definition.check_id,
            name=definition.name,
            area=definition.area,
            confirmation_hint=definition.confirmation_hint,
        )
        for definition in definitions
    }

    _mark_observability_passes(checks, evidence, runtime)
    _apply_findings(checks, findings, evidence, runtime)
    _apply_warning_unknowns(checks, warnings, runtime)

    area_summaries = _area_summaries(definitions, checks)
    log_excerpts = build_log_excerpts(
        evidence=evidence,
        runtime=runtime,
        focus_evidence_ids=_finding_evidence_ids(findings),
    )
    inconclusive_checks = _inconclusive_checks(checks)
    report = DiagnosisReport(
        title="Harrier Initial Diagnosis Report",
        notice=INITIAL_TRIAGE_NOTICE,
        final_root_cause_analysis=False,
        likely_area=_likely_area(root_cause_category, runtime),
        most_suspicious_signal=_suspicious_signal(root_cause_category),
        confidence=_diagnosis_confidence(root_cause_confidence),
        area_summaries=area_summaries,
        evidence_cards=build_evidence_cards(
            findings=findings,
            evidence=evidence,
            area_summaries=area_summaries,
            runtime=runtime,
        ),
        visual_check_tree=build_visual_check_tree(area_summaries),
        log_excerpts=log_excerpts,
        inconclusive_checks=inconclusive_checks,
        next_steps=_next_steps(root_cause_category, runtime, checks),
    )
    return report.model_copy(update={"human_report_markdown": render_human_report(report)})


def build_log_excerpts(
    *,
    evidence: list[EvidenceItem],
    runtime: str,
    focus_evidence_ids: set[str] | None = None,
    max_excerpts: int = MAX_LOG_EXCERPTS,
    max_lines: int = MAX_LOG_EXCERPT_LINES,
    max_line_chars: int = MAX_LOG_EXCERPT_LINE_CHARS,
) -> list[LogExcerpt]:
    candidates = [
        item
        for item in evidence
        if item.excerpt and _is_log_like_evidence(item)
    ]
    if focus_evidence_ids:
        candidates = [item for item in candidates if item.id in focus_evidence_ids]
    candidates.sort(key=_evidence_sort_key, reverse=True)

    return [
        _log_excerpt_from_evidence(
            item,
            runtime=runtime,
            max_lines=max_lines,
            max_line_chars=max_line_chars,
        )
        for item in candidates[:max_excerpts]
    ]


def _finding_evidence_ids(findings: list[Finding]) -> set[str]:
    return {
        evidence_id
        for finding in findings
        if finding.category != "UNKNOWN"
        for evidence_id in finding.evidence_ids
    }


def build_evidence_cards(
    *,
    findings: list[Finding],
    evidence: list[EvidenceItem],
    area_summaries: list[DiagnosisAreaSummary],
    runtime: str,
    max_cards: int = 10,
) -> list[EvidenceCard]:
    evidence_by_id = {item.id: item for item in evidence}
    cards: list[EvidenceCard] = []

    for finding in findings:
        if finding.category == "UNKNOWN":
            continue
        cards.append(
            _finding_evidence_card(
                index=len(cards) + 1,
                finding=finding,
                evidence_by_id=evidence_by_id,
                runtime=runtime,
            )
        )
        if len(cards) >= max_cards:
            return cards

    for check in _checks_by_status(area_summaries, DiagnosisStatus.PASS):
        cards.append(_passing_check_card(index=len(cards) + 1, check=check))
        if len(cards) >= max_cards:
            break

    return cards


def build_visual_check_tree(
    area_summaries: list[DiagnosisAreaSummary],
) -> list[VisualCheckNode]:
    return [
        VisualCheckNode(
            node_id=f"area.{_slug(area.area.value)}",
            label=area.area.value,
            status=area.status,
            children=[
                VisualCheckNode(
                    node_id=check.check_id,
                    label=check.name,
                    status=check.status,
                )
                for check in area.checks
            ],
        )
        for area in area_summaries
    ]


def render_human_report(report: DiagnosisReport) -> str:
    sections = [
        f"# {report.title}",
        "",
        f"> {report.notice}",
        "> These checks are the map for the next detailed investigation, not the final RCA.",
    ]
    section_number = 1

    def add_section(title: str, body: str) -> None:
        nonlocal section_number
        sections.extend(["", f"## {section_number}. {title}", "", body])
        section_number += 1

    add_section("Quick Readout", _quick_readout_table(report))
    add_section("Check Status Details", _triage_board_table(report))
    add_section("Visual Check Map", _visual_tree_text(report.visual_check_tree))

    if report.evidence_cards:
        add_section("Evidence Cards", _evidence_cards_markdown(report))

    if report.log_excerpts:
        add_section("Log Excerpts", _log_excerpts_markdown(report))

    if report.inconclusive_checks:
        add_section("Checks Requiring Follow-Up", _unknowns_table(report))

    if report.next_steps:
        add_section("What Harrier Will Explore Next", _next_steps_markdown(report))

    add_section("Plain-English Readout", _plain_english_readout(report))
    return "\n".join(sections).rstrip() + "\n"


def _finding_evidence_card(
    *,
    index: int,
    finding: Finding,
    evidence_by_id: dict[str, EvidenceItem],
    runtime: str,
) -> EvidenceCard:
    targets = _finding_targets(finding.category, runtime)
    primary_target = targets[0] if targets else None
    definition = _definition_by_id(runtime, primary_target.check_id) if primary_target else None
    related_evidence = [
        evidence_by_id[evidence_id]
        for evidence_id in finding.evidence_ids
        if evidence_id in evidence_by_id
    ]
    first_evidence = related_evidence[0] if related_evidence else None
    status = DiagnosisStatus(primary_target.status) if primary_target else DiagnosisStatus.ISSUE
    area = definition.area if definition else None

    return EvidenceCard(
        card_id=f"evidence-card-{index:03d}",
        title=f"{_status_badge(status)} {_humanize_category(finding.category)}",
        status=status,
        area=area,
        source=first_evidence.source if first_evidence else None,
        source_uri=first_evidence.source_uri if first_evidence else None,
        signal=first_evidence.signal if first_evidence else finding.summary,
        why_it_matters=_why_it_matters(finding.category, area),
        observed=_observed_text(first_evidence, finding),
        interpretation=finding.summary,
        related_finding_id=finding.finding_id,
        evidence_ids=finding.evidence_ids,
        confidence=_diagnosis_confidence(finding.confidence),
        suggested_next_check=definition.confirmation_hint if definition else None,
    )


def _passing_check_card(*, index: int, check: DiagnosisCheck) -> EvidenceCard:
    return EvidenceCard(
        card_id=f"evidence-card-{index:03d}",
        title=f"{_status_badge(DiagnosisStatus.PASS)} No issue signal: {check.name}",
        status=DiagnosisStatus.PASS,
        area=check.area,
        signal=check.summary,
        why_it_matters="This helps narrow the detailed investigation away from this check for now.",
        observed=check.summary,
        interpretation=f"Initial triage did not find an issue signal for {check.name}.",
        evidence_ids=check.evidence_ids,
        suggested_next_check=check.confirmation_hint,
    )


def _quick_readout_table(report: DiagnosisReport) -> str:
    likely_area = report.likely_area.value if report.likely_area else "Not isolated yet"
    suspicious_signal = report.most_suspicious_signal or "No single signal yet"
    return "\n".join(
        [
            "| Item | Result |",
            "|---|---|",
            f"| Likely investigation path | {_area_badge(report.likely_area)} {likely_area} |",
            f"| Most suspicious signal | `{suspicious_signal}` |",
            f"| Confidence | {_confidence_badge(report.confidence)} |",
            "| Report phase | Initial triage, not final RCA |",
        ]
    )


def _triage_board_table(report: DiagnosisReport) -> str:
    rows = ["| Check | Status | Area | Initial Read | Check ID |", "|---|---:|---|---|---|"]
    for area in report.area_summaries:
        for check in area.checks:
            rows.append(
                "| "
                f"{check.name} | {_status_badge(check.status)} | {area.area.value} | "
                f"{_check_readout(check)} | `{check.check_id}` |"
            )
    return "\n".join(rows)


def _check_readout(check: DiagnosisCheck) -> str:
    if check.status in {DiagnosisStatus.UNKNOWN, DiagnosisStatus.NOT_CHECKED}:
        return check.confirmation_hint or check.summary
    return check.summary


def _evidence_cards_markdown(report: DiagnosisReport) -> str:
    blocks = []
    for index, card in enumerate(report.evidence_cards, start=1):
        source = card.source or "derived check"
        source_uri = card.source_uri or "not attached"
        confidence = f" | Confidence: {card.confidence.value}" if card.confidence else ""
        blocks.append(
            "\n".join(
                [
                    f"### Evidence {index}: {card.title}",
                    "",
                    f"Source: `{source}` | Location: `{source_uri}`{confidence}",
                    "",
                    f"**Observed:** {card.observed}",
                    "",
                    f"**Interpretation:** {card.interpretation}",
                    "",
                    f"**Why it matters:** {card.why_it_matters}",
                    "",
                    f"**Next check:** {card.suggested_next_check or 'No specific next check attached.'}",
                ]
            )
        )
    return "\n\n".join(blocks)


def _log_excerpts_markdown(report: DiagnosisReport) -> str:
    blocks = []
    for index, excerpt in enumerate(report.log_excerpts, start=1):
        source = excerpt.source_uri or "source unavailable"
        matched_pattern = excerpt.matched_pattern.rstrip(".")
        truncated = (
            f" Truncated after omitting {excerpt.omitted_line_count} line(s)."
            if excerpt.truncated
            else ""
        )
        blocks.append(
            "\n".join(
                [
                    f"### Log Excerpt {index}: {excerpt.source_type}",
                    "",
                    f"Source: `{source}`",
                    "",
                    f"Matched signal: {matched_pattern}.{truncated}",
                    "",
                    excerpt.fenced_excerpt,
                ]
            )
        )
    return "\n\n".join(blocks)


def _unknowns_table(report: DiagnosisReport) -> str:
    rows = [
        "| Area | Checks Not Fully Evaluated Yet | Why Follow-Up Is Needed | What Would Confirm It |",
        "|---|---|---|---|",
    ]
    for group in _unknowns_by_area(report):
        rows.append(
            "| "
            f"{group.area} | {_open_check_names(group.items)} | "
            f"{_unknown_reason_summary(group.items)} | {_confirmation_focus(group.items)} |"
        )
    return "\n".join(rows)


def _unknowns_by_area(report: DiagnosisReport) -> list[UnknownAreaGroup]:
    grouped: list[UnknownAreaGroup] = []
    for summary in report.area_summaries:
        items = [
            item
            for item in report.inconclusive_checks
            if item.area == summary.area
        ]
        if items:
            grouped.append(UnknownAreaGroup(area=summary.area.value, items=items))
    return grouped


def _open_check_names(items: list[DiagnosisUnknown]) -> str:
    names = [item.name or _humanize_check_id(item.check_id) for item in items]
    visible = names[:4]
    suffix = f"; +{len(names) - len(visible)} more" if len(names) > len(visible) else ""
    return ", ".join(visible) + suffix


def _unknown_reason_summary(items: list[DiagnosisUnknown]) -> str:
    reasons = {item.reason for item in items}
    if reasons == {DiagnosisUnknownReason.EVIDENCE_INCOMPLETE}:
        return (
            "Initial triage has not evaluated "
            f"{_count_label(len(items), 'check')} in this area yet."
        )
    if reasons == {DiagnosisUnknownReason.LOGS_UNAVAILABLE}:
        return "Log evidence is missing or unreadable for these checks."
    if reasons == {DiagnosisUnknownReason.METRICS_UNAVAILABLE}:
        return "Metric evidence is missing or incomplete for these checks."
    if reasons == {DiagnosisUnknownReason.KUBERNETES_ACCESS_UNAVAILABLE}:
        return "Read-only Kubernetes pod diagnostics are unavailable for these checks."
    if reasons == {DiagnosisUnknownReason.NOT_APPLICABLE}:
        return "These checks may not apply to this run."
    if reasons == {DiagnosisUnknownReason.JOB_FAILED_BEFORE_PHASE}:
        return "The job failed before Harrier could evaluate these checks."
    labels = ", ".join(sorted(reason.value for reason in reasons))
    return f"Mixed missing evidence: {labels}."


def _confirmation_focus(items: list[DiagnosisUnknown]) -> str:
    hints = []
    for item in items:
        if item.confirmation_hint and item.confirmation_hint not in hints:
            hints.append(item.confirmation_hint)
    if not hints:
        return "Collect more evidence for these checks."
    visible = hints[:2]
    remaining = len(hints) - len(visible)
    suffix = f" Also review {_count_label(remaining, 'other check')}." if remaining else ""
    return " ".join(visible) + suffix


def _count_label(count: int, singular: str, plural: str | None = None) -> str:
    if count == 1:
        return f"1 {singular}"
    return f"{count} {plural or singular + 's'}"


def _next_steps_markdown(report: DiagnosisReport) -> str:
    return "\n".join(f"{index}. {step}" for index, step in enumerate(report.next_steps, start=1))


def _plain_english_readout(report: DiagnosisReport) -> str:
    issue_areas = [
        area.area.value for area in report.area_summaries if area.status == DiagnosisStatus.ISSUE
    ]
    warn_areas = [
        area.area.value for area in report.area_summaries if area.status == DiagnosisStatus.WARN
    ]
    if issue_areas:
        return (
            "The initial checks point first at "
            f"{', '.join(issue_areas)}. Harrier should deep-dive the checks marked ISSUE, "
            "then use WARN, INCONCLUSIVE, and NOT CHECKED items to confirm whether the first "
            "signal is primary or secondary."
        )
    if warn_areas:
        return (
            "The initial checks did not find a hard failure, but warning signals appeared in "
            f"{', '.join(warn_areas)}. Harrier should collect more evidence before calling a final root cause."
        )
    return (
        "The initial checks have not isolated a likely failure area yet. Harrier should collect the "
        "missing evidence listed in the inconclusive checks before making a final root-cause call."
    )


def _visual_tree_text(nodes: list[VisualCheckNode]) -> str:
    lines = ["```text", "Initial Triage"]
    for index, node in enumerate(nodes):
        is_last = index == len(nodes) - 1
        lines.extend(_render_tree_node(node, prefix="", is_last=is_last))
    lines.append("```")
    return "\n".join(lines)


def _render_tree_node(
    node: VisualCheckNode,
    *,
    prefix: str,
    is_last: bool,
) -> list[str]:
    connector = "└─" if is_last else "├─"
    lines = [f"{prefix}{connector} {node.label} {_status_badge(node.status)}"]
    child_prefix = f"{prefix}{'   ' if is_last else '│  '}"
    for index, child in enumerate(node.children):
        lines.extend(
            _render_tree_node(
                child,
                prefix=child_prefix,
                is_last=index == len(node.children) - 1,
            )
        )
    return lines


def _apply_findings(
    checks: dict[str, DiagnosisCheck],
    findings: list[Finding],
    evidence: list[EvidenceItem],
    runtime: str,
) -> None:
    for finding in findings:
        for target in _finding_targets(finding.category, runtime):
            _update_check(
                checks,
                target.check_id,
                DiagnosisStatus(target.status),
                summary=finding.summary,
                evidence_ids=finding.evidence_ids,
            )
    _apply_contextual_passes(checks, findings, evidence, runtime)


def _apply_contextual_passes(
    checks: dict[str, DiagnosisCheck],
    findings: list[Finding],
    evidence: list[EvidenceItem],
    runtime: str,
) -> None:
    categories = {finding.category for finding in findings}
    has_driver_evidence = any(
        item.source == "driver_logs"
        or "driver" in (item.source_uri or "").lower()
        for item in evidence
    )
    if "EXECUTOR_OOM" in categories and "DRIVER_OOM" not in categories and has_driver_evidence:
        driver_check = "spark.driver_worker" if runtime == "emr_serverless" else "spark.driver"
        if driver_check in checks:
            _update_check(
                checks,
                driver_check,
                DiagnosisStatus.PASS,
                summary=(
                    "Driver evidence showed Spark observing executor/container failure, "
                    "but no direct driver memory-exhaustion signal was found in initial triage."
                ),
            )


def _finding_targets(category: str, runtime: str) -> tuple[FindingTarget, ...]:
    runtime_targets = _runtime_specific_targets(category, runtime)
    if runtime_targets:
        return runtime_targets

    generic = {
        "KMS_ACCESS_DENIED": (FindingTarget("infra.kms"),),
        "S3_PATH_MISSING": (FindingTarget("data.input_path"),),
        "BAD_INPUT_DATA": (FindingTarget("data.records"),),
        "OUTPUT_PATH_CONFLICT": (FindingTarget("data.output_path"),),
        "METASTORE_ERROR": (FindingTarget("data.sql"),),
        "DB_CONNECTION_FAILURE": (FindingTarget("data.sql"),),
        "DB_LOCK_TIMEOUT": (FindingTarget("data.sql"),),
        "DB_PARTITION_HOTSPOT": (FindingTarget("data.sql"),),
        "DB_LARGE_JOIN_SPILL": (FindingTarget("data.sql"),),
        "DB_BAD_SQL_PLAN": (FindingTarget("data.sql"),),
        "DB_QUERY_PERFORMANCE": (FindingTarget("data.sql"),),
        "DB_MISSING_INDEX": (FindingTarget("data.sql"),),
        "DRIVER_OOM": (FindingTarget("spark.driver"), FindingTarget("spark.memory")),
        "EXECUTOR_OOM": (FindingTarget("spark.executors"), FindingTarget("spark.memory")),
        "MEMORY_OVERHEAD": (
            FindingTarget("spark.memory"),
            FindingTarget("configuration.spark_config", "WARN"),
        ),
        "EXECUTOR_LOST": (FindingTarget("spark.executors"),),
        "DATA_SKEW": (FindingTarget("spark.shuffle"),),
        "SHUFFLE_SPILL": (FindingTarget("spark.shuffle"),),
        "DEPENDENCY_MISSING": (FindingTarget("spark.dependencies"),),
        "DEPENDENCY_VERSION_CONFLICT": (FindingTarget("spark.dependencies"),),
        "HDFS_FULL": (FindingTarget("infra.storage"),),
        "LIVY_SESSION_FAILURE": (FindingTarget("spark.driver"),),
        "BOOTSTRAP_FAILURE": (FindingTarget("infra.bootstrap"),),
        "CLUSTER_CAPACITY": (FindingTarget("infra.cluster_capacity"),),
        "PYTHON_WORKER_CRASH": (FindingTarget("spark.python_worker"),),
        "RUNNING_JOB_DATA_DELAY": (FindingTarget("spark.shuffle", "WARN"),),
        "RUNNING_JOB_RESOURCE_DELAY": (FindingTarget("infra.cluster_capacity", "WARN"),),
        "RUNNING_JOB_DB_DELAY": (FindingTarget("data.sql", "WARN"),),
    }
    return generic.get(category, ())


def _runtime_specific_targets(category: str, runtime: str) -> tuple[FindingTarget, ...]:
    if runtime == "emr_serverless":
        return {
            "S3_ACCESS_DENIED": (FindingTarget("infra.execution_role"),),
            "KMS_ACCESS_DENIED": (FindingTarget("infra.execution_role"),),
            "EXECUTOR_OOM": (
                FindingTarget("spark.executor_workers"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.worker_sizing", "WARN"),
            ),
            "DRIVER_OOM": (
                FindingTarget("spark.driver_worker"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.worker_sizing", "WARN"),
            ),
            "MEMORY_OVERHEAD": (
                FindingTarget("spark.memory"),
                FindingTarget("configuration.worker_sizing", "WARN"),
            ),
            "EXECUTOR_LOST": (FindingTarget("spark.executor_workers"),),
            "RUNNING_JOB_RESOURCE_DELAY": (FindingTarget("configuration.worker_sizing", "WARN"),),
        }.get(category, ())

    if runtime == "emr_eks":
        return {
            "S3_ACCESS_DENIED": (FindingTarget("infra.execution_role_irsa"),),
            "KMS_ACCESS_DENIED": (FindingTarget("infra.execution_role_irsa"),),
            "EKS_IMAGE_PULL_FAILURE": (FindingTarget("kubernetes.image_pull"),),
            "EKS_DRIVER_POD_FAILED": (
                FindingTarget("kubernetes.driver_pod"),
                FindingTarget("spark.driver", "WARN"),
            ),
            "EKS_EXECUTOR_POD_EVICTED": (
                FindingTarget("kubernetes.executor_pods"),
                FindingTarget("kubernetes.evictions"),
                FindingTarget("spark.executors", "WARN"),
            ),
            "EKS_POD_PENDING": (FindingTarget("kubernetes.scheduling"),),
            "EXECUTOR_OOM": (
                FindingTarget("spark.executors"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
            "DRIVER_OOM": (
                FindingTarget("spark.driver"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
            "MEMORY_OVERHEAD": (
                FindingTarget("spark.memory"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
            "RUNNING_JOB_RESOURCE_DELAY": (
                FindingTarget("kubernetes.scheduling", "WARN"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
        }.get(category, ())

    if category == "S3_ACCESS_DENIED":
        return (FindingTarget("infra.s3_access"),)
    return ()


def _mark_observability_passes(
    checks: dict[str, DiagnosisCheck],
    evidence: list[EvidenceItem],
    runtime: str,
) -> None:
    has_s3_logs = any(_is_s3_log_evidence(item) for item in evidence)
    has_cloudwatch_logs = any(_is_cloudwatch_log_evidence(item) for item in evidence)
    has_runtime_logs = any(
        _is_log_like_evidence(item) and item.source != "kubernetes"
        for item in evidence
    )
    has_metrics = any(item.source == "metrics" for item in evidence)
    has_kubernetes = any(item.source == "kubernetes" for item in evidence)

    if runtime == "emr_ec2":
        if has_runtime_logs:
            _update_check(
                checks,
                "observability.logs",
                DiagnosisStatus.PASS,
                summary="Harrier collected log evidence for the initial triage.",
            )
        if has_s3_logs:
            _update_check(
                checks,
                "infra.s3_access",
                DiagnosisStatus.PASS,
                summary=(
                    "Harrier successfully read S3-hosted EMR log objects for this run. "
                    "Application input/output S3 access remains a separate data-path check."
                ),
            )
        if has_metrics:
            _update_check(
                checks,
                "observability.metrics",
                DiagnosisStatus.PASS,
                summary="Harrier collected metric evidence for the initial triage.",
            )
        return

    if has_s3_logs:
        _update_check(
            checks,
            "observability.s3_logs",
            DiagnosisStatus.PASS,
            summary="Harrier collected S3 log evidence for the initial triage.",
        )
    if has_cloudwatch_logs:
        _update_check(
            checks,
            "observability.cloudwatch_logs",
            DiagnosisStatus.PASS,
            summary="Harrier collected CloudWatch log evidence for the initial triage.",
        )
    elif has_runtime_logs:
        log_check = "observability.s3_logs" if runtime != "emr_ec2" else "observability.logs"
        _update_check(
            checks,
            log_check,
            DiagnosisStatus.PASS,
            summary="Harrier collected log evidence for the initial triage.",
        )
    if has_metrics:
        _update_check(
            checks,
            "observability.metrics",
            DiagnosisStatus.PASS,
            summary="Harrier collected metric evidence for the initial triage.",
        )
    if runtime == "emr_eks" and has_kubernetes:
        _update_check(
            checks,
            "observability.kubernetes_access",
            DiagnosisStatus.PASS,
            summary="Harrier collected read-only Kubernetes pod evidence.",
        )


def _apply_warning_unknowns(
    checks: dict[str, DiagnosisCheck],
    warnings: list[str],
    runtime: str,
) -> None:
    warning_text = "\n".join(warnings).lower()
    if not warning_text:
        if not any(_is_pass_or_issue(check) for check in checks.values()):
            _set_unknown_reason(
                checks,
                tuple(checks),
                DiagnosisUnknownReason.EVIDENCE_INCOMPLETE,
                "Harrier does not yet have enough evidence to evaluate this check.",
            )
        return

    if "log collection skipped" in warning_text or " logs " in warning_text or "getlogevents" in warning_text:
        log_check_ids = ("observability.logs", "observability.s3_logs", "observability.cloudwatch_logs")
        _set_unknown_reason(
            checks,
            log_check_ids,
            DiagnosisUnknownReason.LOGS_UNAVAILABLE,
            "Log evidence was unavailable, unreadable, or not configured for this investigation.",
        )

    if "metric collection" in warning_text or "missing_metric_data" in warning_text or " metrics " in warning_text:
        _set_unknown_reason(
            checks,
            ("observability.metrics",),
            DiagnosisUnknownReason.METRICS_UNAVAILABLE,
            "Metric evidence was unavailable or incomplete for this investigation.",
        )

    if runtime == "emr_eks" and (
        "kubernetes diagnostics" in warning_text
        or "kubectl" in warning_text
        or "kubernetes" in warning_text
    ):
        _set_unknown_reason(
            checks,
            (
                "observability.kubernetes_access",
                "kubernetes.namespace",
                "kubernetes.driver_pod",
                "kubernetes.executor_pods",
                "kubernetes.image_pull",
                "kubernetes.scheduling",
                "kubernetes.evictions",
            ),
            DiagnosisUnknownReason.KUBERNETES_ACCESS_UNAVAILABLE,
            "Read-only Kubernetes pod diagnostics were unavailable or incomplete.",
        )


def _set_unknown_reason(
    checks: dict[str, DiagnosisCheck],
    check_ids: tuple[str, ...],
    reason: DiagnosisUnknownReason,
    detail: str,
) -> None:
    for check_id in check_ids:
        check = checks.get(check_id)
        if check is None or check.status not in {DiagnosisStatus.UNKNOWN, DiagnosisStatus.NOT_CHECKED}:
            continue
        checks[check_id] = check.model_copy(
            update={
                "status": DiagnosisStatus.UNKNOWN,
                "summary": detail,
                "unknown_reason": reason,
            }
        )


def _update_check(
    checks: dict[str, DiagnosisCheck],
    check_id: str,
    status: DiagnosisStatus,
    *,
    summary: str,
    evidence_ids: list[str] | None = None,
) -> None:
    check = checks.get(check_id)
    if check is None:
        return

    if _status_rank(status) < _status_rank(check.status):
        merged_evidence_ids = [*check.evidence_ids, *(evidence_ids or [])]
        checks[check_id] = check.model_copy(
            update={"evidence_ids": _unique_strings(merged_evidence_ids)}
        )
        return

    checks[check_id] = check.model_copy(
        update={
            "status": status,
            "summary": summary,
            "evidence_ids": _unique_strings([*check.evidence_ids, *(evidence_ids or [])]),
            "unknown_reason": None,
        }
    )


def _area_summaries(
    definitions: tuple[CheckDefinition, ...],
    checks: dict[str, DiagnosisCheck],
) -> list[DiagnosisAreaSummary]:
    ordered_areas: list[DiagnosisArea] = []
    for definition in definitions:
        if definition.area not in ordered_areas:
            ordered_areas.append(definition.area)

    summaries = []
    for area in ordered_areas:
        area_checks = [
            checks[definition.check_id]
            for definition in definitions
            if definition.area == area and definition.check_id in checks
        ]
        status = _area_status(area_checks)
        summaries.append(
            DiagnosisAreaSummary(
                area=area,
                status=status,
                summary=_area_summary_text(area, status, area_checks),
                checks=area_checks,
            )
        )
    return summaries


def _area_status(checks: list[DiagnosisCheck]) -> DiagnosisStatus:
    if any(check.status == DiagnosisStatus.ISSUE for check in checks):
        return DiagnosisStatus.ISSUE
    if any(check.status == DiagnosisStatus.WARN for check in checks):
        return DiagnosisStatus.WARN
    if any(check.status == DiagnosisStatus.UNKNOWN for check in checks):
        return DiagnosisStatus.UNKNOWN
    if checks and all(check.status == DiagnosisStatus.PASS for check in checks):
        return DiagnosisStatus.PASS
    if any(check.status == DiagnosisStatus.NOT_CHECKED for check in checks):
        return DiagnosisStatus.NOT_CHECKED
    return DiagnosisStatus.NOT_CHECKED


def _area_summary_text(
    area: DiagnosisArea,
    status: DiagnosisStatus,
    checks: list[DiagnosisCheck],
) -> str:
    if status == DiagnosisStatus.ISSUE:
        failed = ", ".join(check.name for check in checks if check.status == DiagnosisStatus.ISSUE)
        return f"Initial triage found issue signals in {failed}."
    if status == DiagnosisStatus.WARN:
        warned = ", ".join(check.name for check in checks if check.status == DiagnosisStatus.WARN)
        return f"Initial triage found warning signals in {warned}."
    if status == DiagnosisStatus.PASS:
        return f"Initial triage found available evidence for {area.value} and no issue signal."
    if any(check.status == DiagnosisStatus.PASS for check in checks):
        return f"Some {area.value} checks had evidence, but other checks have not been evaluated yet."
    if status == DiagnosisStatus.UNKNOWN:
        return f"Initial triage tried to evaluate {area.value}, but the available evidence is incomplete."
    return f"Initial triage has not evaluated {area.value} yet."


def _inconclusive_checks(checks: dict[str, DiagnosisCheck]) -> list[DiagnosisUnknown]:
    unknowns = [
        DiagnosisUnknown(
            check_id=check.check_id,
            name=check.name,
            area=check.area,
            reason=check.unknown_reason or DiagnosisUnknownReason.EVIDENCE_INCOMPLETE,
            detail=check.summary,
            confirmation_hint=check.confirmation_hint,
        )
        for check in checks.values()
        if check.status in {DiagnosisStatus.UNKNOWN, DiagnosisStatus.NOT_CHECKED}
    ]
    unknowns.sort(key=_unknown_sort_key)
    return unknowns


def _unknown_sort_key(item: DiagnosisUnknown) -> tuple[int, str]:
    reason_rank = {
        DiagnosisUnknownReason.LOGS_UNAVAILABLE: 0,
        DiagnosisUnknownReason.METRICS_UNAVAILABLE: 1,
        DiagnosisUnknownReason.KUBERNETES_ACCESS_UNAVAILABLE: 2,
        DiagnosisUnknownReason.JOB_FAILED_BEFORE_PHASE: 3,
        DiagnosisUnknownReason.NOT_APPLICABLE: 4,
        DiagnosisUnknownReason.EVIDENCE_INCOMPLETE: 5,
    }
    return reason_rank.get(item.reason, 99), item.check_id


def _humanize_check_id(check_id: str) -> str:
    label = check_id.rsplit(".", 1)[-1].replace("_", " ").strip()
    return label[:1].upper() + label[1:] if label else check_id


def _next_steps(
    root_cause_category: str | None,
    runtime: str,
    checks: dict[str, DiagnosisCheck],
) -> list[str]:
    steps = [
        "Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.",
    ]
    likely_area = _likely_area(root_cause_category, runtime)
    if likely_area is not None:
        steps.append(f"Deep-dive the {likely_area.value} checks that are marked ISSUE or WARN.")
    if any(check.status in {DiagnosisStatus.UNKNOWN, DiagnosisStatus.NOT_CHECKED} for check in checks.values()):
        steps.append(
            "Review NOT CHECKED items by collecting the missing logs, metrics, or runtime diagnostics."
        )
    return steps


def _likely_area(root_cause_category: str | None, runtime: str) -> DiagnosisArea | None:
    targets = _finding_targets(root_cause_category or "UNKNOWN", runtime)
    for target in targets:
        definition = _definition_by_id(runtime, target.check_id)
        if definition is not None:
            return definition.area
    return None


def _definition_by_id(runtime: str, check_id: str) -> CheckDefinition | None:
    for definition in CHECK_DEFINITIONS.get(runtime, CHECK_DEFINITIONS["emr_ec2"]):
        if definition.check_id == check_id:
            return definition
    return None


def _log_excerpt_from_evidence(
    evidence: EvidenceItem,
    *,
    runtime: str,
    max_lines: int,
    max_line_chars: int,
) -> LogExcerpt:
    raw_lines = [line.rstrip() for line in (evidence.excerpt or "").splitlines()]
    raw_lines = [line for line in raw_lines if line.strip()]
    excerpt_lines = [_truncate_line(line, max_line_chars) for line in raw_lines[:max_lines]]
    omitted = max(0, len(raw_lines) - len(excerpt_lines))
    truncated = omitted > 0 or any(len(line) > max_line_chars for line in raw_lines[:max_lines])

    return LogExcerpt(
        source_type=_source_label(evidence),
        runtime=runtime,
        source_uri=evidence.source_uri,
        timestamp_start=evidence.timestamp,
        timestamp_end=evidence.timestamp,
        matched_pattern=evidence.signal,
        excerpt_lines=excerpt_lines,
        truncated=truncated,
        omitted_line_count=omitted,
        fenced_excerpt=_fenced_log_excerpt(excerpt_lines),
    )


def _is_log_like_evidence(evidence: EvidenceItem) -> bool:
    if evidence.source in {"driver_logs", "executor_logs", "controller_logs", "logs", "s3_logs"}:
        return True
    if evidence.source == "kubernetes":
        return True
    uri = evidence.source_uri or ""
    return uri.startswith("s3://") or uri.startswith("cloudwatch://")


def _is_s3_log_evidence(evidence: EvidenceItem) -> bool:
    return _is_log_like_evidence(evidence) and (evidence.source_uri or "").startswith("s3://")


def _is_cloudwatch_log_evidence(evidence: EvidenceItem) -> bool:
    return _is_log_like_evidence(evidence) and (evidence.source_uri or "").startswith("cloudwatch://")


def _source_label(evidence: EvidenceItem) -> str:
    if evidence.source == "driver_logs":
        return "driver log"
    if evidence.source == "executor_logs":
        return "executor log"
    if evidence.source == "controller_logs":
        return "controller/submitter log"
    if evidence.source == "kubernetes":
        return "EKS pod log"
    if (evidence.source_uri or "").startswith("cloudwatch://"):
        return "CloudWatch log stream"
    if (evidence.source_uri or "").startswith("s3://"):
        return "S3 log object"
    return evidence.source


def _fenced_log_excerpt(lines: list[str]) -> str:
    if not lines:
        return "```log\n```"
    return "```log\n" + "\n".join(lines) + "\n```"


def _truncate_line(line: str, max_chars: int) -> str:
    if len(line) <= max_chars:
        return line
    return f"{line[: max_chars - 16]} ... [truncated]"


def _suspicious_signal(root_cause_category: str | None) -> str | None:
    if root_cause_category in {None, "UNKNOWN"}:
        return None
    return root_cause_category


def _diagnosis_confidence(score: float | None) -> DiagnosisConfidence:
    if score is None:
        return DiagnosisConfidence.LOW
    if score >= 0.85:
        return DiagnosisConfidence.HIGH
    if score >= 0.65:
        return DiagnosisConfidence.MEDIUM_HIGH
    if score >= 0.4:
        return DiagnosisConfidence.MEDIUM
    return DiagnosisConfidence.LOW


def _evidence_sort_key(evidence: EvidenceItem) -> tuple[int, float]:
    severity_rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}
    timestamp = evidence.timestamp.timestamp() if evidence.timestamp else 0.0
    return severity_rank.get(evidence.severity, 0), timestamp


def _status_rank(status: DiagnosisStatus) -> int:
    return {
        DiagnosisStatus.NOT_CHECKED: 0,
        DiagnosisStatus.UNKNOWN: 1,
        DiagnosisStatus.PASS: 2,
        DiagnosisStatus.WARN: 3,
        DiagnosisStatus.ISSUE: 4,
    }[status]


def _is_pass_or_issue(check: DiagnosisCheck) -> bool:
    return check.status in {DiagnosisStatus.PASS, DiagnosisStatus.WARN, DiagnosisStatus.ISSUE}


def _checks_by_status(
    area_summaries: list[DiagnosisAreaSummary],
    status: DiagnosisStatus,
) -> list[DiagnosisCheck]:
    return [
        check
        for area in area_summaries
        for check in area.checks
        if check.status == status
    ]


def _status_badge(status: DiagnosisStatus) -> str:
    return {
        DiagnosisStatus.PASS: "🟢 PASS",
        DiagnosisStatus.ISSUE: "🔴 ISSUE",
        DiagnosisStatus.WARN: "🟡 WARN",
        DiagnosisStatus.UNKNOWN: "⚪ INCONCLUSIVE",
        DiagnosisStatus.NOT_CHECKED: "⚪ NOT CHECKED",
    }[status]


def _area_badge(area: DiagnosisArea | None) -> str:
    if area is None:
        return "⚪"
    return {
        DiagnosisArea.INFRASTRUCTURE: "🛠️",
        DiagnosisArea.DATA: "📊",
        DiagnosisArea.SPARK_RUNTIME: "⚡",
        DiagnosisArea.OBSERVABILITY: "🔎",
        DiagnosisArea.CONFIGURATION: "⚙️",
        DiagnosisArea.KUBERNETES: "☸️",
    }[area]


def _confidence_badge(confidence: DiagnosisConfidence) -> str:
    return {
        DiagnosisConfidence.HIGH: "🟢 High",
        DiagnosisConfidence.MEDIUM_HIGH: "🟡 Medium-High",
        DiagnosisConfidence.MEDIUM: "🟡 Medium",
        DiagnosisConfidence.LOW: "⚪ Low",
    }[confidence]


def _humanize_category(category: str) -> str:
    return category.replace("_", " ").title()


def _why_it_matters(category: str, area: DiagnosisArea | None) -> str:
    category_text = _humanize_category(category).lower()
    if area == DiagnosisArea.INFRASTRUCTURE:
        return f"{category_text} can prevent the job from reaching or safely using runtime resources."
    if area == DiagnosisArea.DATA:
        return f"{category_text} can make an otherwise healthy Spark job fail on input, output, SQL, or catalog state."
    if area == DiagnosisArea.KUBERNETES:
        return f"{category_text} can stop EMR on EKS before Spark gets a stable driver or executor pod."
    if area == DiagnosisArea.SPARK_RUNTIME:
        return f"{category_text} points to Spark execution behavior after the job started running."
    if area == DiagnosisArea.CONFIGURATION:
        return f"{category_text} may require runtime configuration or sizing changes before retrying."
    return f"{category_text} is relevant to the next detailed investigation path."


def _observed_text(evidence: EvidenceItem | None, finding: Finding) -> str:
    if evidence is None:
        return finding.summary
    if evidence.excerpt:
        first_line = next((line.strip() for line in evidence.excerpt.splitlines() if line.strip()), "")
        if first_line:
            return _truncate_line(first_line, 240)
    return evidence.signal


def _slug(value: str) -> str:
    return value.lower().replace(" / ", "-").replace("/", "-").replace(" ", "-")


def _unique_strings(values: list[str]) -> list[str]:
    seen = set()
    unique = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique
