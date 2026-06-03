import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.reporting.diagnosis import build_diagnosis_report


GOLDEN_DIR = Path(__file__).parent / "golden" / "diagnosis_reports"
UPDATE_GOLDENS = os.getenv("HARRIER_UPDATE_GOLDENS") == "1"
STAMP = datetime(2026, 6, 1, 1, 2, tzinfo=timezone.utc)


@dataclass(frozen=True)
class GoldenCase:
    name: str
    runtime: str
    findings: list[Finding]
    evidence: list[EvidenceItem]
    warnings: list[str]
    root_cause_category: str
    root_cause_confidence: float


def test_golden_diagnosis_reports_match_snapshots():
    for case in _golden_cases():
        actual = _render(case)
        path = GOLDEN_DIR / f"{case.name}.md"

        if UPDATE_GOLDENS:
            GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(actual, encoding="utf-8")

        assert path.exists(), f"Missing golden report snapshot: {path}"
        assert actual == path.read_text(encoding="utf-8")


def test_golden_reports_keep_initial_triage_contract_and_status_symbols():
    rendered = {case.name: _render(case) for case in _golden_cases()}

    for markdown in rendered.values():
        assert "# Harrier Initial Diagnosis Report" in markdown
        assert "initial triage checks, not the final root-cause analysis" in markdown
        assert "| Report phase | Initial triage, not final RCA |" in markdown
        assert "## 3. Visual Check Map" in markdown
        assert "⚪ NOT CHECKED" in markdown
        assert (
            "Checks Requiring Follow-Up" in markdown
            or "## 6. Open Checks" in markdown
            or "## 4. Open Checks" in markdown
        )

    assert "🔴 ISSUE" in rendered["ec2_shuffle_failure"]
    assert "🟡 WARN" in rendered["serverless_worker_oom"]
    assert "☸️ Kubernetes" in rendered["eks_pod_pending"]
    assert "LOGS_UNAVAILABLE" in rendered["unknown_incomplete_evidence"]
    assert "METRICS_UNAVAILABLE" in rendered["unknown_incomplete_evidence"]
    assert "```log\nstage 14 started" in rendered["ec2_shuffle_failure"]


def test_golden_runtime_trees_remain_runtime_specific():
    ec2 = _render(_case_by_name("ec2_shuffle_failure"))
    serverless = _render(_case_by_name("serverless_worker_oom"))
    eks = _render(_case_by_name("eks_pod_pending"))

    assert "ResourceManager / YARN" in ec2
    assert "Driver worker" not in ec2

    assert "Driver worker" in serverless
    assert "ResourceManager / YARN" not in serverless

    assert "Kubernetes 🔴 ISSUE" in eks
    assert "Scheduling 🔴 ISSUE" in eks
    assert "ResourceManager / YARN" not in eks


def test_golden_log_truncation_is_visible():
    markdown = _render(_case_by_name("serverless_worker_oom"))

    assert "Truncated after omitting" in markdown
    assert "... [truncated]" in markdown


def _render(case: GoldenCase) -> str:
    return build_diagnosis_report(
        runtime=case.runtime,
        findings=case.findings,
        evidence=case.evidence,
        warnings=case.warnings,
        root_cause_category=case.root_cause_category,
        root_cause_confidence=case.root_cause_confidence,
    ).human_report_markdown


def _case_by_name(name: str) -> GoldenCase:
    for case in _golden_cases():
        if case.name == name:
            return case
    raise AssertionError(f"Missing golden case: {name}")


def _golden_cases() -> list[GoldenCase]:
    return [
        GoldenCase(
            name="ec2_shuffle_failure",
            runtime="emr_ec2",
            findings=[
                _finding(
                    "finding-001",
                    "SHUFFLE_SPILL",
                    "Spark shuffle spill is slowing the job or exhausting local disk.",
                    ["ev-001"],
                    severity="medium",
                    confidence=0.82,
                )
            ],
            evidence=[
                _evidence(
                    "ev-001",
                    source="executor_logs",
                    source_uri="s3://logs/emr/j-123/containers/executor/stderr.gz",
                    signal="Task reported memory bytes spilled and disk bytes spilled.",
                    excerpt=(
                        "stage 14 started\n"
                        "Task reported memory bytes spilled and disk bytes spilled\n"
                        "task failed after retries"
                    ),
                    severity="medium",
                )
            ],
            warnings=[],
            root_cause_category="SHUFFLE_SPILL",
            root_cause_confidence=0.82,
        ),
        GoldenCase(
            name="serverless_worker_oom",
            runtime="emr_serverless",
            findings=[
                _finding(
                    "finding-001",
                    "EXECUTOR_OOM",
                    "A Spark executor or worker ran out of memory.",
                    ["ev-001"],
                    severity="critical",
                    confidence=0.9,
                )
            ],
            evidence=[
                _evidence(
                    "ev-001",
                    source="executor_logs",
                    source_uri="cloudwatch:///aws/emr-serverless/jobs/executor/stderr",
                    signal="Log contains an out-of-memory or YARN memory kill signal.",
                    excerpt="\n".join(
                        [
                            "executor 1 java.lang.OutOfMemoryError: Java heap space " + ("x" * 260),
                            "task retry 1",
                            "task retry 2",
                            "task retry 3",
                            "task retry 4",
                            "task retry 5",
                            "executor terminated",
                            "job failed",
                            "driver observed failed stage",
                        ]
                    ),
                    severity="critical",
                )
            ],
            warnings=[],
            root_cause_category="EXECUTOR_OOM",
            root_cause_confidence=0.9,
        ),
        GoldenCase(
            name="eks_pod_pending",
            runtime="emr_eks",
            findings=[
                _finding(
                    "finding-001",
                    "EKS_POD_PENDING",
                    "An EMR on EKS pod is pending or unschedulable instead of running.",
                    ["ev-k8s-001"],
                    severity="high",
                    confidence=0.88,
                )
            ],
            evidence=[
                _evidence(
                    "ev-k8s-001",
                    source="kubernetes",
                    source_uri="kubernetes://analytics-dev/emr-jobs/pods/driver",
                    signal="EKS pod pending: pod driver phase=Pending pending_reason=Unschedulable.",
                    excerpt="pod=driver phase=Pending reason=Unschedulable",
                    severity="high",
                )
            ],
            warnings=[],
            root_cause_category="EKS_POD_PENDING",
            root_cause_confidence=0.88,
        ),
        GoldenCase(
            name="iam_access_denied",
            runtime="emr_ec2",
            findings=[
                _finding(
                    "finding-001",
                    "S3_ACCESS_DENIED",
                    "S3 permissions prevent the job from reading or writing an object path.",
                    ["ev-001"],
                    severity="high",
                    confidence=0.86,
                )
            ],
            evidence=[
                _evidence(
                    "ev-001",
                    source="driver_logs",
                    source_uri="s3://logs/emr/j-123/steps/s-123/stderr.gz",
                    signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    severity="high",
                )
            ],
            warnings=[],
            root_cause_category="S3_ACCESS_DENIED",
            root_cause_confidence=0.86,
        ),
        GoldenCase(
            name="unknown_incomplete_evidence",
            runtime="emr_eks",
            findings=[
                _finding(
                    "finding-001",
                    "UNKNOWN",
                    "No known Harrier failure pattern matched the available evidence.",
                    [],
                    severity="low",
                    confidence=0.1,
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
        ),
    ]


def _evidence(
    evidence_id: str,
    *,
    source: str,
    source_uri: str,
    signal: str,
    excerpt: str,
    severity: str,
) -> EvidenceItem:
    return EvidenceItem(
        id=evidence_id,
        source=source,
        source_uri=source_uri,
        timestamp=STAMP,
        severity=severity,
        signal=signal,
        excerpt=excerpt,
        redacted=True,
    )


def _finding(
    finding_id: str,
    category: str,
    summary: str,
    evidence_ids: list[str],
    *,
    severity: str,
    confidence: float,
) -> Finding:
    return Finding(
        finding_id=finding_id,
        category=category,
        severity=severity,
        confidence=confidence,
        summary=summary,
        evidence_ids=evidence_ids,
        affected_component="component",
    )
