from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from harrier_mcp.analyzers.cloudwatch_metrics import CloudWatchMetricsCollector
from harrier_mcp.analyzers.cloudwatch_log_collector import CloudWatchLogCollector
from harrier_mcp.analyzers.code_analyzer import CodeAnalyzer
from harrier_mcp.analyzers.db_analyzer import DBConfig, DBConnection, DBFinding, Psycopg2Connection, analyze_db
from harrier_mcp.analyzers.emr_collector import EMRCollector
from harrier_mcp.analyzers.emr_eks_collector import EmrEksCollector
from harrier_mcp.analyzers.emr_serverless_collector import EmrServerlessCollector
from harrier_mcp.analyzers.emr_serverless_metrics import EmrServerlessMetricsCollector
from harrier_mcp.analyzers.kubernetes_diagnostics import KubernetesDiagnosticsCollector
from harrier_mcp.analyzers.log_classifier import ClassificationResult, classify_evidence
from harrier_mcp.analyzers.running_job_delay import analyze_running_job_delay
from harrier_mcp.analyzers.s3_log_source_collector import S3LogSourceCollector
from harrier_mcp.analyzers.s3_log_collector import S3LogCollector
from harrier_mcp.bedrock.reasoning import refine_report
from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.investigation import SparkDeployMode, SparkJobState
from harrier_mcp.models.recommendation import Recommendation
from harrier_mcp.models.report import InvestigationReport
from harrier_mcp.models.tool_contracts import (
    EvidenceSummary,
    RecommendationSummary,
    RootCauseSummary,
    StartInvestigationRequest,
    StartInvestigationResponse,
)
from harrier_mcp.recommendations.engine import recommend_for_findings
from harrier_mcp.reporting.diagnosis import build_diagnosis_report
from harrier_mcp.runtimes.base import collect_runtime_evidence
from harrier_mcp.runtimes.router import RuntimeRouter
from harrier_mcp.storage.local import InvestigationStore, get_default_store


NEXT_TOOLS = [
    "harrier_get_investigation_report",
    "harrier_get_evidence",
    "harrier_prepare_pr",
]


@dataclass
class InvestigationServices:
    emr_collector: EMRCollector | None = None
    s3_log_collector: S3LogCollector | None = None
    cloudwatch_collector: CloudWatchMetricsCollector | None = None
    serverless_collector: EmrServerlessCollector | None = None
    s3_log_source_collector: S3LogSourceCollector | None = None
    cloudwatch_log_collector: CloudWatchLogCollector | None = None
    serverless_metric_collector: EmrServerlessMetricsCollector | None = None
    eks_collector: EmrEksCollector | None = None
    kubernetes_collector: KubernetesDiagnosticsCollector | None = None
    # Code analyzer: if None, a no-op CodeAnalyzer() is used (no GitHub client).
    code_analyzer_instance: CodeAnalyzer | None = None
    # DB connection: if provided, used directly (allows test injection).
    # Production builds the connection from request.database_connection.
    db_connection: DBConnection | None = None
    # Bedrock: set enable_bedrock_reasoning=True and optionally inject a client.
    enable_bedrock_reasoning: bool = False
    bedrock_client: Any | None = None
    bedrock_region: str = "us-east-1"
    runtime_router_instance: RuntimeRouter | None = None
    store: InvestigationStore | None = None
    investigation_id_factory: Callable[[], str] = field(
        default_factory=lambda: lambda: f"inv-local-{uuid4().hex[:12]}"
    )

    def emr(self) -> EMRCollector:
        return self.emr_collector or EMRCollector()

    def s3_logs(self) -> S3LogCollector:
        return self.s3_log_collector or S3LogCollector()

    def cloudwatch(self) -> CloudWatchMetricsCollector:
        return self.cloudwatch_collector or CloudWatchMetricsCollector()

    def serverless(self) -> EmrServerlessCollector:
        return self.serverless_collector or EmrServerlessCollector()

    def s3_log_sources(self) -> S3LogSourceCollector:
        return self.s3_log_source_collector or S3LogSourceCollector()

    def cloudwatch_logs(self) -> CloudWatchLogCollector:
        return self.cloudwatch_log_collector or CloudWatchLogCollector()

    def serverless_metrics(self) -> EmrServerlessMetricsCollector:
        return self.serverless_metric_collector or EmrServerlessMetricsCollector()

    def eks(self) -> EmrEksCollector:
        return self.eks_collector or EmrEksCollector()

    def kubernetes_diagnostics(self) -> KubernetesDiagnosticsCollector:
        return self.kubernetes_collector or KubernetesDiagnosticsCollector()

    def runtime_router(self) -> RuntimeRouter:
        return self.runtime_router_instance or RuntimeRouter.from_collectors(
            emr_collector=self.emr(),
            s3_log_collector=self.s3_logs(),
            cloudwatch_collector=self.cloudwatch(),
            serverless_collector=self.serverless(),
            s3_log_source_collector=self.s3_log_sources(),
            cloudwatch_log_collector=self.cloudwatch_logs(),
            serverless_metric_collector=self.serverless_metrics(),
            eks_collector=self.eks(),
            kubernetes_collector=self.kubernetes_diagnostics(),
        )

    def code_analyzer(self) -> CodeAnalyzer:
        return self.code_analyzer_instance or CodeAnalyzer()

    def investigation_store(self) -> InvestigationStore:
        return self.store or get_default_store()


def start_emr_investigation(
    payload: StartInvestigationRequest | dict,
    *,
    services: InvestigationServices | None = None,
) -> StartInvestigationResponse:
    request = StartInvestigationRequest.model_validate(payload)
    services = services or InvestigationServices()
    investigation_id = services.investigation_id_factory()

    if request.job_state == "running" and request.diagnostic_signals is not None:
        return _complete_from_running_signals(investigation_id, request, services)

    if request.runtime == "emr_ec2" and _should_return_running_evidence_gap(request):
        return _complete_from_running_signals(investigation_id, request, services)

    if request.runtime == "emr_ec2" and _should_return_no_collector_evidence_gap(request):
        return _complete_from_running_signals(investigation_id, request, services)

    return _complete_from_collectors(investigation_id, request, services)


def _complete_from_collectors(
    investigation_id: str,
    request: StartInvestigationRequest,
    services: InvestigationServices,
) -> StartInvestigationResponse:
    provider = services.runtime_router().provider_for(request)
    runtime_collection = collect_runtime_evidence(provider, request)
    evidence = list(runtime_collection.evidence)
    warnings = list(runtime_collection.warnings)
    timeline = list(runtime_collection.timeline)
    effective_deploy_mode = runtime_collection.deploy_mode
    effective_job_state = runtime_collection.job_state

    # --- Code analyzer (runs when repo context is present) ------------------
    extra_recommendations: list[Recommendation] = []
    extra_findings: list[Finding] = []

    if request.repo is not None:
        try:
            code_result = services.code_analyzer().analyze(
                repo=request.repo,
                job_files=[],
                log_evidence=evidence,
            )
            evidence.extend(code_result.evidence)
            extra_recommendations.extend(code_result.recommendations)
            warnings.extend(
                f"Code analysis {w.code}: {w.message}"
                for w in code_result.warnings
                if not w.recoverable
            )
        except Exception as error:  # pragma: no cover
            warnings.append(f"Code analysis failed: {error}")

    # --- DB analyzer (runs when a database_connection is provided) ----------
    db_conn = _resolve_db_connection(request, services)
    if db_conn is not None:
        try:
            db_result = analyze_db(
                db_conn,
                jdbc_table=_extract_jdbc_table(evidence),
                log_evidence=evidence,
            )
            evidence.extend(db_result.evidence)
            extra_recommendations.extend(db_result.recommendations)
            extra_findings.extend(
                _db_finding_to_finding(f, i)
                for i, f in enumerate(db_result.findings, start=1)
            )
            warnings.extend(
                f"DB {w.code}: {w.message}"
                for w in db_result.warnings
                if not w.recoverable
            )
        except Exception as error:  # pragma: no cover
            warnings.append(f"DB analysis failed: {error}")
        finally:
            try:
                db_conn.close()
            except Exception:
                pass

    # --- Pattern classification and rule-based recommendations --------------
    classification = classify_evidence(evidence)
    findings = _findings_with_linked_evidence(classification, evidence)
    findings.extend(extra_findings)
    _link_evidence_to_findings(extra_findings, evidence)

    recommendations = recommend_for_findings(
        findings,
        runtime=request.runtime,
        evidence=evidence,
        warnings=[*warnings, *classification.warnings],
    )
    recommendations.extend(extra_recommendations)
    root_cause = _root_cause_from_finding(classification.primary_finding)

    report = _report(
        investigation_id=investigation_id,
        request=request,
        root_cause=root_cause,
        evidence=evidence,
        findings=findings,
        recommendations=recommendations,
        timeline=timeline,
        warnings=[*warnings, *classification.warnings],
        deploy_mode=effective_deploy_mode,
        job_state=effective_job_state,
    )

    # --- Bedrock reasoning (optional, refines wording only) -----------------
    if services.enable_bedrock_reasoning:
        try:
            reasoning_result = refine_report(
                report,
                region=services.bedrock_region,
                bedrock_client=services.bedrock_client,
            )
            report = reasoning_result.report
            if reasoning_result.fallback_reason:
                warnings.append(f"Bedrock reasoning skipped: {reasoning_result.fallback_reason}")
                report = report.model_copy(update={"warnings": [*report.warnings, warnings[-1]]})
        except Exception as error:  # pragma: no cover
            warnings.append(f"Bedrock reasoning failed: {error}")

    services.investigation_store().save_report(report)
    return _response_from_report(report, request)


def _complete_from_running_signals(
    investigation_id: str,
    request: StartInvestigationRequest,
    services: InvestigationServices,
) -> StartInvestigationResponse:
    running_job_analysis = analyze_running_job_delay(request)
    if running_job_analysis is None:
        root_cause = RootCauseSummary(
            category="UNKNOWN",
            summary="No collector evidence or running-job diagnostic signals were available.",
            confidence=0.1,
            affected_component="unknown",
        )
        evidence = []
    else:
        root_cause = running_job_analysis.root_cause
        evidence = _evidence_from_summaries(running_job_analysis.evidence_summary)

    finding = Finding(
        finding_id="finding-001",
        category=root_cause.category,
        severity=_max_evidence_severity(evidence),
        confidence=root_cause.confidence,
        summary=root_cause.summary,
        evidence_ids=[item.id for item in evidence],
        affected_component=root_cause.affected_component,
    )
    _link_evidence_to_findings([finding], evidence)
    recommendations = recommend_for_findings(
        [finding],
        runtime=request.runtime,
        evidence=evidence,
        warnings=[],
    )
    report = _report(
        investigation_id=investigation_id,
        request=request,
        root_cause=root_cause,
        evidence=evidence,
        findings=[finding],
        recommendations=recommendations,
        timeline=[],
        warnings=[],
        deploy_mode=request.deploy_mode,
        job_state=request.job_state,
    )
    services.investigation_store().save_report(report)
    return _response_from_report(report, request)


def _should_return_running_evidence_gap(request: StartInvestigationRequest) -> bool:
    return (
        request.job_state == "running"
        and request.diagnostic_signals is None
        and request.yarn_application_id is None
        and request.step_id is None
        and request.time_window is None
    )


def _should_return_no_collector_evidence_gap(request: StartInvestigationRequest) -> bool:
    return request.yarn_application_id is None and request.step_id is None and request.time_window is None


def _report(
    *,
    investigation_id: str,
    request: StartInvestigationRequest,
    root_cause: RootCauseSummary,
    evidence: list[EvidenceItem],
    findings: list[Finding],
    recommendations: list[Recommendation],
    timeline: list[dict],
    warnings: list[str],
    deploy_mode: SparkDeployMode,
    job_state: SparkJobState,
) -> InvestigationReport:
    return InvestigationReport(
        investigation_id=investigation_id,
        executive_summary=_executive_summary(root_cause),
        technical_summary=_technical_summary(root_cause, evidence, findings, warnings),
        diagnosis_report=build_diagnosis_report(
            runtime=request.runtime,
            findings=findings,
            evidence=evidence,
            warnings=warnings,
            root_cause_category=root_cause.category,
            root_cause_confidence=root_cause.confidence,
        ),
        root_cause={
            **root_cause.model_dump(mode="json"),
            "deploy_mode": deploy_mode,
            "job_state": job_state,
            "request": request.model_dump(mode="json"),
        },
        timeline=timeline,
        evidence=evidence,
        findings=findings,
        recommendations=recommendations,
        pr_preview={},
        warnings=warnings,
    )


def _response_from_report(
    report: InvestigationReport,
    request: StartInvestigationRequest,
) -> StartInvestigationResponse:
    root_cause = RootCauseSummary(
        category=report.root_cause["category"],
        summary=report.root_cause["summary"],
        confidence=report.root_cause["confidence"],
        affected_component=report.root_cause["affected_component"],
    )
    return StartInvestigationResponse(
        investigation_id=report.investigation_id,
        status="completed",
        root_cause=root_cause,
        diagnosis_report=report.diagnosis_report,
        evidence_summary=[
            EvidenceSummary(source=item.source, signal=item.signal, severity=item.severity)
            for item in report.evidence[:10]
        ],
        recommendations=[
            RecommendationSummary(
                type=item.type,
                title=item.title,
                risk=item.risk,
                pr_ready=item.pr_ready,
            )
            for item in report.recommendations[:10]
        ],
        next_tools=NEXT_TOOLS,
        request=request.model_dump(mode="json"),
        warnings=report.warnings,
    )


def _resolve_db_connection(
    request: StartInvestigationRequest,
    services: InvestigationServices,
) -> DBConnection | None:
    if services.db_connection is not None:
        return services.db_connection
    if not request.database_connection:
        return None
    try:
        config = _parse_db_uri(request.database_connection)
        return Psycopg2Connection(config)
    except Exception:
        return None


def _parse_db_uri(uri: str) -> DBConfig:
    parsed = urlparse(uri)
    return DBConfig(
        host=parsed.hostname or "localhost",
        port=parsed.port or 5432,
        database=(parsed.path or "/").lstrip("/") or "postgres",
        user=parsed.username or "",
        password=parsed.password or "",
    )


def _extract_jdbc_table(evidence: list[EvidenceItem]) -> str | None:
    import re
    _TABLE_RE = re.compile(r"(?i)\b(?:from|join|into|table)\s+([a-z_][a-z0-9_.]*)")
    for item in evidence:
        for text in (item.signal, item.excerpt):
            if not text:
                continue
            match = _TABLE_RE.search(text)
            if match:
                return match.group(1).split(".")[-1]
    return None


def _db_finding_to_finding(db_finding: DBFinding, index: int) -> Finding:
    return Finding(
        finding_id=f"finding-db-{index:03d}",
        category=db_finding.category,
        severity=db_finding.severity,
        confidence=db_finding.confidence,
        summary=db_finding.summary,
        evidence_ids=[ev.id for ev in db_finding.evidence],
        affected_component="postgresql",
    )


def _root_cause_from_finding(finding: Finding) -> RootCauseSummary:
    return RootCauseSummary(
        category=finding.category,
        summary=finding.summary,
        confidence=finding.confidence,
        affected_component=finding.affected_component or "unknown",
    )


def _findings_with_linked_evidence(
    classification: ClassificationResult,
    evidence: list[EvidenceItem],
) -> list[Finding]:
    findings = classification.findings
    _link_evidence_to_findings(findings, evidence)
    return findings


def _link_evidence_to_findings(findings: list[Finding], evidence: list[EvidenceItem]) -> None:
    finding_by_evidence_id = {
        evidence_id: finding.finding_id
        for finding in findings
        for evidence_id in finding.evidence_ids
    }
    for item in evidence:
        if item.id in finding_by_evidence_id:
            item.linked_finding = finding_by_evidence_id[item.id]


def _evidence_from_summaries(summaries: list[EvidenceSummary]) -> list[EvidenceItem]:
    return [
        EvidenceItem(
            id=f"ev-running-{index:03d}",
            source=item.source,
            severity=item.severity,
            signal=item.signal,
            excerpt=item.signal,
            redacted=True,
        )
        for index, item in enumerate(summaries, start=1)
    ]


def _max_evidence_severity(evidence: list[EvidenceItem]) -> str:
    rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}
    if not evidence:
        return "low"
    return max((item.severity for item in evidence), key=lambda severity: rank.get(severity, 0))


def _cluster_timeline(cluster_details) -> list[dict]:
    status = cluster_details.status
    return _timeline_events(
        [
            ("cluster_created", status.timeline.creation),
            ("cluster_ready", status.timeline.ready),
            ("cluster_started", status.timeline.start),
            ("cluster_ended", status.timeline.end),
        ],
        "emr",
    )


def _step_timeline(step_details) -> list[dict]:
    status = step_details.status
    return _timeline_events(
        [
            ("step_created", status.timeline.creation),
            ("step_started", status.timeline.start),
            ("step_ended", status.timeline.end),
        ],
        "emr",
    )


def _timeline_events(events: list[tuple[str, datetime | None]], source: str) -> list[dict]:
    return [
        {"event": event, "source": source, "timestamp": _json_datetime(timestamp)}
        for event, timestamp in events
        if timestamp is not None
    ]


def _json_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _warning_text(prefix: str, warning) -> str:
    code = getattr(warning, "code", "WARNING")
    operation = getattr(warning, "operation", None)
    message = getattr(warning, "message", str(warning))
    if operation:
        return f"{prefix} {operation} {code}: {message}"
    return f"{prefix} {code}: {message}"


def _executive_summary(root_cause: RootCauseSummary) -> str:
    return f"Harrier identified {root_cause.category} with {root_cause.confidence:.0%} confidence."


def _technical_summary(
    root_cause: RootCauseSummary,
    evidence: list[EvidenceItem],
    findings: list[Finding],
    warnings: list[str],
) -> str:
    return (
        f"Primary finding: {root_cause.summary} "
        f"Evidence items: {len(evidence)}. Findings: {len(findings)}. Warnings: {len(warnings)}."
    )
