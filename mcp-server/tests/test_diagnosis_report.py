from datetime import datetime, timezone

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.report import (
    INITIAL_TRIAGE_NOTICE,
    DiagnosisArea,
    DiagnosisConfidence,
    DiagnosisPhase,
    DiagnosisReport,
    DiagnosisStatus,
    DiagnosisUnknownReason,
)
from harrier_mcp.reporting.diagnosis import build_diagnosis_report, build_log_excerpts
from harrier_mcp.storage.local import MemoryInvestigationStore
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


def test_initial_triage_report_declares_scope_and_default_ec2_areas():
    report = DiagnosisReport.initial_triage(
        runtime="emr_ec2",
        root_cause_category="S3_ACCESS_DENIED",
        root_cause_confidence=0.86,
    )

    assert report.title == "Harrier Initial Diagnosis Report"
    assert report.phase == DiagnosisPhase.INITIAL_TRIAGE
    assert report.notice == INITIAL_TRIAGE_NOTICE
    assert report.final_root_cause_analysis is False
    assert report.most_suspicious_signal == "S3_ACCESS_DENIED"
    assert report.confidence == DiagnosisConfidence.HIGH
    assert [item.area for item in report.area_summaries] == [
        DiagnosisArea.INFRASTRUCTURE,
        DiagnosisArea.DATA,
        DiagnosisArea.SPARK_RUNTIME,
        DiagnosisArea.OBSERVABILITY,
        DiagnosisArea.CONFIGURATION,
    ]
    assert {item.status for item in report.area_summaries} == {DiagnosisStatus.NOT_CHECKED}


def test_initial_triage_report_includes_kubernetes_for_eks_runtime():
    report = DiagnosisReport.initial_triage(
        runtime="emr_eks",
        root_cause_category="EKS_POD_PENDING",
        root_cause_confidence=0.72,
    )

    assert report.confidence == DiagnosisConfidence.MEDIUM_HIGH
    assert [item.area for item in report.area_summaries] == [
        DiagnosisArea.INFRASTRUCTURE,
        DiagnosisArea.DATA,
        DiagnosisArea.KUBERNETES,
        DiagnosisArea.SPARK_RUNTIME,
        DiagnosisArea.OBSERVABILITY,
        DiagnosisArea.CONFIGURATION,
    ]


def test_unknown_root_cause_does_not_claim_a_suspicious_signal():
    report = DiagnosisReport.initial_triage(
        runtime="emr_serverless",
        root_cause_category="UNKNOWN",
        root_cause_confidence=0.1,
    )

    assert report.most_suspicious_signal is None
    assert report.confidence == DiagnosisConfidence.LOW


def test_start_investigation_stores_initial_diagnosis_report():
    store = MemoryInvestigationStore()
    response = start_emr_investigation(
        {
            "account_id": "111122223333",
            "region": "ap-southeast-2",
            "cluster_id": "j-XXXXXXXXXXXXX",
            "job_state": "running",
        },
        services=InvestigationServices(
            store=store,
            investigation_id_factory=lambda: "inv-diagnosis-slice-32",
        ),
    )

    assert response.diagnosis_report is not None
    assert response.diagnosis_report.phase == DiagnosisPhase.INITIAL_TRIAGE
    assert response.diagnosis_report.final_root_cause_analysis is False
    assert "initial triage checks" in response.diagnosis_report.notice
    assert response.diagnosis_report.human_report_markdown.startswith(
        "# Harrier Initial Diagnosis Report"
    )

    stored = get_investigation_report(
        {"investigation_id": "inv-diagnosis-slice-32"},
        store=store,
    )

    assert stored.diagnosis_report is not None
    assert stored.diagnosis_report.phase == DiagnosisPhase.INITIAL_TRIAGE
    assert stored.diagnosis_report.area_summaries
    assert stored.human_report_markdown == stored.diagnosis_report.human_report_markdown


def test_diagnosis_mapping_flags_ec2_infra_issue_without_false_data_failure():
    evidence = [
        _evidence(
            "ev-001",
            source="executor_logs",
            source_uri="s3://logs/executor/stderr.gz",
            signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
            excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
        ),
        _evidence(
            "ev-noise",
            source="executor_logs",
            source_uri="s3://logs/executor/launch_container.sh.gz",
            signal="Log contains an out-of-memory or YARN memory kill signal.",
            excerpt="launch java -Xmx4743m",
            severity="critical",
        ),
    ]
    findings = [
        _finding(
            "finding-001",
            category="S3_ACCESS_DENIED",
            summary="S3 permissions prevent the job from reading or writing an object path.",
            evidence_ids=["ev-001"],
        )
    ]

    report = build_diagnosis_report(
        runtime="emr_ec2",
        findings=findings,
        evidence=evidence,
        warnings=[],
        root_cause_category="S3_ACCESS_DENIED",
        root_cause_confidence=0.86,
    )

    assert report.likely_area == DiagnosisArea.INFRASTRUCTURE
    assert _check(report, "infra.s3_access").status == DiagnosisStatus.ISSUE
    assert _check(report, "infra.s3_access").evidence_ids == ["ev-001"]
    assert _check(report, "observability.logs").status == DiagnosisStatus.PASS
    assert _area(report, DiagnosisArea.INFRASTRUCTURE).status == DiagnosisStatus.ISSUE
    assert _area(report, DiagnosisArea.DATA).status == DiagnosisStatus.NOT_CHECKED
    assert report.log_excerpts[0].source_type == "executor log"
    assert len(report.log_excerpts) == 1
    assert "AccessDenied while reading" in report.log_excerpts[0].fenced_excerpt
    assert "-Xmx4743m" not in report.human_report_markdown
    assert report.evidence_cards[0].related_finding_id == "finding-001"
    assert report.evidence_cards[0].title.startswith("🔴 ISSUE")
    assert report.visual_check_tree[0].label == "Infrastructure"
    assert _tree_child(report, "Infrastructure", "S3 access").status == DiagnosisStatus.ISSUE
    assert "## 3. Visual Check Map" in report.human_report_markdown
    assert "## 4. Evidence Cards" in report.human_report_markdown
    assert "```log\nAccessDenied while reading" in report.human_report_markdown


def test_serverless_executor_oom_maps_to_worker_sizing_warning():
    evidence = [
        _evidence(
            "ev-001",
            source="executor_logs",
            source_uri="cloudwatch:///aws/emr-serverless/jobs/executor/stderr",
            signal="Log contains an out-of-memory or YARN memory kill signal.",
            excerpt="executor 1 java.lang.OutOfMemoryError: Java heap space",
            severity="critical",
        )
    ]
    findings = [
        _finding(
            "finding-001",
            category="EXECUTOR_OOM",
            summary="A Spark executor or worker ran out of memory.",
            evidence_ids=["ev-001"],
            severity="critical",
            confidence=0.9,
        )
    ]

    report = build_diagnosis_report(
        runtime="emr_serverless",
        findings=findings,
        evidence=evidence,
        warnings=[],
        root_cause_category="EXECUTOR_OOM",
        root_cause_confidence=0.9,
    )

    assert report.likely_area == DiagnosisArea.SPARK_RUNTIME
    assert _check(report, "spark.executor_workers").status == DiagnosisStatus.ISSUE
    assert _check(report, "spark.memory").status == DiagnosisStatus.ISSUE
    assert _check(report, "configuration.worker_sizing").status == DiagnosisStatus.WARN
    assert _check(report, "observability.cloudwatch_logs").status == DiagnosisStatus.PASS
    spark_node = _tree_node(report, "Spark Runtime")
    assert [child.label for child in spark_node.children] == [
        "Driver worker",
        "Executor workers",
        "Shuffle",
        "Memory",
        "Dependencies",
    ]


def test_ec2_executor_oom_with_s3_driver_logs_marks_s3_and_driver_clean():
    evidence = [
        _evidence(
            "ev-driver-001",
            source="driver_logs",
            source_uri="s3://harrier-demo-logs/emr/j-123/containers/driver/stderr.gz",
            signal="Log contains an out-of-memory or YARN memory kill signal.",
            excerpt=(
                "ExecutorLostFailure: executor 0 java.lang.OutOfMemoryError: Java heap space; "
                "container killed by YARN for exceeding physical memory"
            ),
            severity="critical",
        ),
        _evidence(
            "ev-executor-001",
            source="executor_logs",
            source_uri="s3://harrier-demo-logs/emr/j-123/containers/executor/stderr.gz",
            signal="Log contains an out-of-memory or YARN memory kill signal.",
            excerpt="executor 0 java.lang.OutOfMemoryError: Java heap space",
            severity="critical",
        ),
    ]
    findings = [
        _finding(
            "finding-001",
            category="EXECUTOR_OOM",
            summary="A Spark executor or YARN container ran out of memory.",
            evidence_ids=["ev-driver-001", "ev-executor-001"],
            severity="critical",
            confidence=0.95,
        )
    ]

    report = build_diagnosis_report(
        runtime="emr_ec2",
        findings=findings,
        evidence=evidence,
        warnings=[],
        root_cause_category="EXECUTOR_OOM",
        root_cause_confidence=0.95,
    )

    assert _check(report, "spark.driver").status == DiagnosisStatus.PASS
    assert _check(report, "spark.executors").status == DiagnosisStatus.ISSUE
    assert _check(report, "infra.s3_access").status == DiagnosisStatus.PASS
    assert "| Check | Status | Area | Initial Read | Check ID |" in report.human_report_markdown
    assert (
        "| S3 access | 🟢 PASS | Infrastructure | Harrier successfully read S3-hosted EMR log objects"
        in report.human_report_markdown
    )
    assert (
        "| Executors | 🔴 ISSUE | Spark Runtime | A Spark executor or YARN container ran out of memory."
        in report.human_report_markdown
    )
    assert "Checks Requiring Follow-Up" in report.human_report_markdown
    assert "Unknown Checks" not in report.human_report_markdown


def test_eks_pod_pending_maps_to_kubernetes_scheduling_issue():
    evidence = [
        _evidence(
            "ev-k8s-001",
            source="kubernetes",
            source_uri="kubernetes://analytics-dev/emr-jobs/pods/driver",
            signal="EKS pod pending: pod driver phase=Pending pending_reason=Unschedulable.",
            excerpt="pod=driver phase=Pending reason=Unschedulable",
            severity="high",
        )
    ]
    findings = [
        _finding(
            "finding-001",
            category="EKS_POD_PENDING",
            summary="An EMR on EKS pod is pending or unschedulable instead of running.",
            evidence_ids=["ev-k8s-001"],
            confidence=0.88,
        )
    ]

    report = build_diagnosis_report(
        runtime="emr_eks",
        findings=findings,
        evidence=evidence,
        warnings=[],
        root_cause_category="EKS_POD_PENDING",
        root_cause_confidence=0.88,
    )

    assert report.likely_area == DiagnosisArea.KUBERNETES
    assert _check(report, "kubernetes.scheduling").status == DiagnosisStatus.ISSUE
    assert _check(report, "observability.kubernetes_access").status == DiagnosisStatus.PASS
    assert _check(report, "observability.s3_logs").status == DiagnosisStatus.NOT_CHECKED
    assert _area(report, DiagnosisArea.KUBERNETES).status == DiagnosisStatus.ISSUE
    assert _tree_child(report, "Kubernetes", "Scheduling").status == DiagnosisStatus.ISSUE
    assert "☸️ Kubernetes" in report.human_report_markdown


def test_unknown_reasons_are_explicit_for_missing_logs_metrics_and_kubernetes_access():
    report = build_diagnosis_report(
        runtime="emr_eks",
        findings=[
            _finding(
                "finding-001",
                category="UNKNOWN",
                summary="No known Harrier failure pattern matched the available evidence.",
            )
        ],
        evidence=[],
        warnings=[
            "EMR on EKS log collection skipped: no S3 or CloudWatch log configuration was available.",
            "EMR on EKS metric collection is not implemented in Slice 26.",
            "EMR on EKS Kubernetes diagnostics InspectPods NOT_CONFIGURED: client unavailable.",
        ],
        root_cause_category="UNKNOWN",
        root_cause_confidence=0.1,
    )

    assert report.likely_area is None
    assert report.most_suspicious_signal is None
    assert _check(report, "observability.s3_logs").unknown_reason == (
        DiagnosisUnknownReason.LOGS_UNAVAILABLE
    )
    assert _check(report, "observability.metrics").unknown_reason == (
        DiagnosisUnknownReason.METRICS_UNAVAILABLE
    )
    assert _check(report, "kubernetes.driver_pod").unknown_reason == (
        DiagnosisUnknownReason.KUBERNETES_ACCESS_UNAVAILABLE
    )
    assert any(item.check_id == "kubernetes.driver_pod" for item in report.inconclusive_checks)
    assert "| Kubernetes | Driver pod, Evictions, Executor pods, Image pull; +2 more |" in (
        report.human_report_markdown
    )
    assert "| `kubernetes.driver_pod` | Kubernetes |" not in report.human_report_markdown


def test_log_excerpts_are_limited_and_fenced():
    evidence = [
        _evidence(
            "ev-001",
            source="driver_logs",
            source_uri="cloudwatch:///aws/emr-serverless/jobs/driver/stderr",
            signal="Log contains a shuffle spill signal.",
            excerpt="\n".join(
                [
                    "stage 14 started",
                    "shuffle spill detected " + ("x" * 120),
                    "task retry 1",
                    "task retry 2",
                    "task failed",
                ]
            ),
            severity="high",
        )
    ]

    excerpts = build_log_excerpts(
        evidence=evidence,
        runtime="emr_serverless",
        max_excerpts=1,
        max_lines=3,
        max_line_chars=60,
    )

    assert len(excerpts) == 1
    assert excerpts[0].source_type == "driver log"
    assert excerpts[0].matched_pattern == "Log contains a shuffle spill signal."
    assert excerpts[0].excerpt_lines == [
        "stage 14 started",
        "shuffle spill detected xxxxxxxxxxxxxxxxxxxxx ... [truncated]",
        "task retry 1",
    ]
    assert excerpts[0].truncated is True
    assert excerpts[0].omitted_line_count == 2
    assert excerpts[0].fenced_excerpt.startswith("```log\nstage 14 started")
    assert excerpts[0].fenced_excerpt.endswith("\n```")


def _evidence(
    evidence_id: str,
    *,
    source: str,
    signal: str,
    excerpt: str,
    source_uri: str | None = None,
    severity: str = "high",
) -> EvidenceItem:
    return EvidenceItem(
        id=evidence_id,
        source=source,
        source_uri=source_uri,
        timestamp=datetime(2026, 6, 1, 1, 2, tzinfo=timezone.utc),
        severity=severity,
        signal=signal,
        excerpt=excerpt,
        redacted=True,
    )


def _finding(
    finding_id: str,
    *,
    category: str,
    summary: str,
    evidence_ids: list[str] | None = None,
    severity: str = "high",
    confidence: float = 0.86,
) -> Finding:
    return Finding(
        finding_id=finding_id,
        category=category,
        severity=severity,
        confidence=confidence,
        summary=summary,
        evidence_ids=evidence_ids or [],
        affected_component="component",
    )


def _check(report: DiagnosisReport, check_id: str):
    for area in report.area_summaries:
        for check in area.checks:
            if check.check_id == check_id:
                return check
    raise AssertionError(f"Missing check {check_id}")


def _area(report: DiagnosisReport, area: DiagnosisArea):
    for item in report.area_summaries:
        if item.area == area:
            return item
    raise AssertionError(f"Missing area {area}")


def _tree_node(report: DiagnosisReport, label: str):
    for node in report.visual_check_tree:
        if node.label == label:
            return node
    raise AssertionError(f"Missing tree node {label}")


def _tree_child(report: DiagnosisReport, area_label: str, child_label: str):
    for child in _tree_node(report, area_label).children:
        if child.label == child_label:
            return child
    raise AssertionError(f"Missing tree child {area_label}/{child_label}")
