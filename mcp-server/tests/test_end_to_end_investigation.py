from datetime import datetime, timezone

from harrier_mcp.analyzers.cloudwatch_metrics import CloudWatchMetricCollectionResult
from harrier_mcp.analyzers.emr_collector import (
    ClusterDetails,
    StepDetails,
    StatusSummary,
    Timeline,
)
from harrier_mcp.analyzers.s3_log_collector import S3LogCollectionResult
from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.investigation import TimeWindow
from harrier_mcp.storage.local import LocalInvestigationStore, MemoryInvestigationStore
from harrier_mcp.tools.get_evidence import get_evidence
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
CLUSTER_ID = "j-1234567890ABC"
STEP_ID = "s-1234567890ABC"
START = datetime(2026, 5, 27, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 27, 1, 30, tzinfo=timezone.utc)


def test_mocked_emr_incident_returns_evidence_root_cause_and_recommendations():
    store = MemoryInvestigationStore()
    emr = FakeEMRCollector()
    s3_logs = FakeS3LogCollector(
        evidence=[
            EvidenceItem(
                id="ev-log-001",
                source="executor_logs",
                severity="high",
                signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                redacted=True,
            )
        ]
    )
    cloudwatch = FakeCloudWatchCollector()
    services = InvestigationServices(
        emr_collector=emr,
        s3_log_collector=s3_logs,
        cloudwatch_collector=cloudwatch,
        store=store,
        investigation_id_factory=lambda: "inv-test-001",
    )

    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
            "time_window": {"start": START, "end": END},
        },
        services=services,
    )

    assert response.investigation_id == "inv-test-001"
    assert response.root_cause.category == "S3_ACCESS_DENIED"
    assert response.evidence_summary[0].source == "executor_logs"
    assert response.recommendations[0].type == "IAM"
    assert emr.cluster_called is True
    assert emr.step_called is True
    assert s3_logs.called_with["deploy_mode"] == "cluster"
    assert cloudwatch.called_with["time_window"].start == START

    report = get_investigation_report(
        {"investigation_id": response.investigation_id},
        store=store,
    )
    assert report.executive_summary.startswith("Harrier identified S3_ACCESS_DENIED")
    assert report.findings[0]["category"] == "S3_ACCESS_DENIED"
    assert report.recommendations[0]["type"] == "IAM"
    assert report.validation_steps
    assert report.rollback_plan

    filtered = get_evidence(
        {
            "investigation_id": response.investigation_id,
            "evidence_type": "executor_logs",
            "severity": "high",
        },
        store=store,
    )
    assert [item.id for item in filtered.evidence] == ["ev-log-001"]
    assert filtered.evidence[0].linked_finding == "finding-001"


def test_partial_collector_failure_stores_report_warnings():
    store = MemoryInvestigationStore()
    services = InvestigationServices(
        emr_collector=FakeEMRCollector(),
        s3_log_collector=FailingS3LogCollector(),
        cloudwatch_collector=FakeCloudWatchCollector(),
        store=store,
        investigation_id_factory=lambda: "inv-test-partial",
    )

    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
        },
        services=services,
    )

    assert response.status == "completed"
    assert response.root_cause.category == "UNKNOWN"
    assert any("S3 log collection failed" in warning for warning in response.warnings)
    assert any("CloudWatch metric collection skipped" in warning for warning in response.warnings)

    report = get_investigation_report(
        {"investigation_id": response.investigation_id},
        store=store,
    )
    assert report.evidence == []
    assert any("S3 log collection failed" in warning for warning in store.get_report("inv-test-partial").warnings)


def test_running_job_diagnostic_path_stores_report_without_terminal_failure():
    store = MemoryInvestigationStore()
    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "job_state": "running",
            "diagnostic_signals": {
                "pending_containers": 4,
                "yarn_memory_available_percent": 6,
            },
        },
        services=InvestigationServices(
            store=store,
            investigation_id_factory=lambda: "inv-test-running",
        ),
    )

    assert response.root_cause.category == "RUNNING_JOB_RESOURCE_DELAY"
    assert response.recommendations[0].type == "SPARK_CONFIG"

    report = get_investigation_report(
        {"investigation_id": "inv-test-running"},
        store=store,
    )
    assert report.findings[0]["category"] == "RUNNING_JOB_RESOURCE_DELAY"
    assert report.evidence[0].linked_finding == "finding-001"


def test_local_store_round_trips_report_between_tool_calls(tmp_path):
    services = InvestigationServices(
        emr_collector=FakeEMRCollector(),
        s3_log_collector=FakeS3LogCollector(
            evidence=[
                EvidenceItem(
                    id="ev-log-001",
                    source="executor_logs",
                    severity="high",
                    signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    redacted=True,
                )
            ]
        ),
        cloudwatch_collector=FakeCloudWatchCollector(),
        store=LocalInvestigationStore(tmp_path),
        investigation_id_factory=lambda: "inv-file-backed",
    )
    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
            "time_window": {"start": START, "end": END},
        },
        services=services,
    )

    report = get_investigation_report(
        {"investigation_id": response.investigation_id},
        store=LocalInvestigationStore(tmp_path),
    )

    assert report.findings[0]["category"] == "S3_ACCESS_DENIED"
    assert report.evidence[0].id == "ev-log-001"


class FakeEMRCollector:
    def __init__(self) -> None:
        self.cluster_called = False
        self.step_called = False

    def get_cluster_details(self, account_id: str, region: str, cluster_id: str) -> ClusterDetails:
        self.cluster_called = True
        return ClusterDetails(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            name="harrier-demo",
            log_uri="s3://harrier-demo-logs/emr/",
            status=StatusSummary(timeline=Timeline(creation=START)),
        )

    def get_step_details(
        self,
        account_id: str,
        region: str,
        cluster_id: str,
        step_id: str | None,
    ) -> StepDetails:
        self.step_called = True
        return StepDetails(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            step_id=step_id,
            name="failed step",
            status=StatusSummary(state="FAILED", timeline=Timeline(start=START, end=END)),
            inferred_deploy_mode="cluster",
            application_id="application_1748300000000_0001",
            job_state="failed",
        )


class FakeS3LogCollector:
    def __init__(self, evidence: list[EvidenceItem]) -> None:
        self.evidence = evidence
        self.called_with = {}

    def collect_logs(self, **kwargs) -> S3LogCollectionResult:
        self.called_with = kwargs
        return S3LogCollectionResult(
            bucket="harrier-demo-logs",
            prefix="emr",
            cluster_prefix="emr/j-1234567890ABC",
            cluster_id=kwargs["cluster_id"],
            step_id=kwargs["step_id"],
            application_id=kwargs["application_id"],
            requested_deploy_mode=kwargs["deploy_mode"],
            inferred_deploy_mode=kwargs["deploy_mode"],
            evidence=self.evidence,
        )


class FailingS3LogCollector:
    def collect_logs(self, **kwargs) -> S3LogCollectionResult:
        raise RuntimeError("simulated S3 failure")


class FakeCloudWatchCollector:
    def __init__(self) -> None:
        self.called_with = {}

    def collect_metrics(
        self,
        account_id: str,
        region: str,
        cluster_id: str,
        time_window: TimeWindow,
        *,
        log_timestamps=None,
    ) -> CloudWatchMetricCollectionResult:
        self.called_with = {
            "account_id": account_id,
            "region": region,
            "cluster_id": cluster_id,
            "time_window": time_window,
            "log_timestamps": log_timestamps,
        }
        return CloudWatchMetricCollectionResult(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            start=time_window.start,
            end=time_window.end,
        )
