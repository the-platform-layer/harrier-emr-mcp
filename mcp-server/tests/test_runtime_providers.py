from datetime import datetime, timezone
from typing import Any

from harrier_mcp.analyzers.cloudwatch_metrics import CloudWatchMetricCollectionResult
from harrier_mcp.analyzers.emr_collector import ClusterDetails, StepDetails, StatusSummary, Timeline
from harrier_mcp.analyzers.s3_log_collector import LogObjectSummary, S3LogCollectionResult
from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.investigation import TimeWindow
from harrier_mcp.models.tool_contracts import StartInvestigationRequest
from harrier_mcp.runtimes.base import (
    RuntimeJobMetadata,
    RuntimeLogEvidence,
    RuntimeMetricEvidence,
    collect_runtime_evidence,
)
from harrier_mcp.runtimes.emr_ec2 import EmrEc2Provider
from harrier_mcp.runtimes.emr_eks import EmrEksProvider
from harrier_mcp.runtimes.emr_serverless import EmrServerlessProvider
from harrier_mcp.runtimes.router import PendingRuntimeProvider, RuntimeRouter
from harrier_mcp.storage.local import MemoryInvestigationStore
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
CLUSTER_ID = "j-1234567890ABC"
STEP_ID = "s-1234567890ABC"
APP_ID = "application_1748300000000_0001"
START = datetime(2026, 5, 27, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 27, 1, 30, tzinfo=timezone.utc)


def test_ec2_provider_collects_metadata_logs_metrics_and_timeline():
    emr = FakeEMRCollector()
    s3_logs = FakeS3LogCollector()
    cloudwatch = FakeCloudWatchCollector()
    request = StartInvestigationRequest.model_validate(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
            "time_window": {"start": START, "end": END},
        }
    )
    provider = EmrEc2Provider(
        emr_collector=emr,
        s3_log_collector=s3_logs,
        cloudwatch_collector=cloudwatch,
    )

    collection = collect_runtime_evidence(provider, request)

    assert emr.cluster_called is True
    assert emr.step_called is True
    assert s3_logs.called_with["application_id"] == APP_ID
    assert s3_logs.called_with["deploy_mode"] == "cluster"
    assert cloudwatch.called_with["log_timestamps"] == [END]
    assert collection.deploy_mode == "cluster"
    assert collection.job_state == "failed"
    assert [item.id for item in collection.evidence] == ["ev-log-001", "ev-metric-001"]
    assert [event["event"] for event in collection.timeline] == [
        "cluster_created",
        "step_started",
        "step_ended",
    ]


def test_runtime_router_returns_ec2_serverless_and_eks_providers():
    router = RuntimeRouter.from_collectors(
        emr_collector=FakeEMRCollector(),
        s3_log_collector=FakeS3LogCollector(),
        cloudwatch_collector=FakeCloudWatchCollector(),
    )
    ec2_request = StartInvestigationRequest.model_validate(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
        }
    )
    serverless_request = StartInvestigationRequest.model_validate(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "runtime": "emr_serverless",
            "target": {
                "serverless_application_id": "00f1abcd2efg3hij",
                "job_run_id": "00f1abcd2efg3hij-000001",
            },
        }
    )
    eks_request = StartInvestigationRequest.model_validate(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "runtime": "emr_eks",
            "target": {
                "virtual_cluster_id": "vc-1234567890abcdef0",
                "job_run_id": "job-run-123",
            },
        }
    )

    assert isinstance(router.provider_for(ec2_request), EmrEc2Provider)
    assert isinstance(router.provider_for(serverless_request), EmrServerlessProvider)
    assert isinstance(router.provider_for(eks_request), EmrEksProvider)


def test_pending_runtime_provider_returns_validation_warning_only():
    request = StartInvestigationRequest.model_validate(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "runtime": "emr_eks",
            "target": {
                "virtual_cluster_id": "vc-1234567890abcdef0",
                "job_run_id": "job-run-123",
            },
        }
    )

    collection = collect_runtime_evidence(PendingRuntimeProvider("emr_eks"), request)

    assert collection.evidence == []
    assert collection.timeline == []
    assert collection.deploy_mode == "unknown"
    assert collection.job_state == "unknown"
    assert "runtime-specific collectors are not implemented yet" in collection.warnings[0]


def test_start_investigation_uses_runtime_router_provider():
    store = MemoryInvestigationStore()
    provider = StaticRuntimeProvider()
    router = SpyRuntimeRouter(provider)

    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
        },
        services=InvestigationServices(
            runtime_router_instance=router,
            store=store,
            investigation_id_factory=lambda: "inv-router-001",
        ),
    )

    assert router.called_with == "emr_ec2"
    assert provider.metadata_called is True
    assert response.root_cause.category == "S3_ACCESS_DENIED"
    assert store.get_report("inv-router-001").evidence[0].id == "ev-router-001"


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
            status=StatusSummary(state="FAILED", timeline=Timeline(start=START, end=END)),
            inferred_deploy_mode="cluster",
            application_id=APP_ID,
            job_state="failed",
        )


class FakeS3LogCollector:
    def __init__(self) -> None:
        self.called_with: dict[str, Any] = {}

    def collect_logs(self, **kwargs) -> S3LogCollectionResult:
        self.called_with = kwargs
        return S3LogCollectionResult(
            bucket="harrier-demo-logs",
            prefix="emr",
            cluster_prefix=f"emr/{CLUSTER_ID}",
            cluster_id=kwargs["cluster_id"],
            step_id=kwargs["step_id"],
            application_id=kwargs["application_id"],
            requested_deploy_mode=kwargs["deploy_mode"],
            inferred_deploy_mode=kwargs["deploy_mode"],
            discovered_logs=[
                LogObjectSummary(
                    key="emr/j-123/containers/application/stdout.gz",
                    size=123,
                    last_modified=END,
                    role="executor",
                    source_uri="s3://harrier-demo-logs/emr/j-123/containers/application/stdout.gz",
                    gzip=True,
                )
            ],
            evidence=[
                EvidenceItem(
                    id="ev-log-001",
                    source="executor_logs",
                    severity="high",
                    signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    redacted=True,
                )
            ],
        )


class FakeCloudWatchCollector:
    def __init__(self) -> None:
        self.called_with: dict[str, Any] = {}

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
            evidence=[
                EvidenceItem(
                    id="ev-metric-001",
                    source="metrics",
                    severity="medium",
                    signal="CloudWatch metric evidence",
                    excerpt="CloudWatch metric evidence",
                    redacted=True,
                )
            ],
        )


class StaticRuntimeProvider:
    runtime = "emr_ec2"

    def __init__(self) -> None:
        self.metadata_called = False

    def collect_job_metadata(self, request):
        self.metadata_called = True
        return RuntimeJobMetadata(
            runtime="emr_ec2",
            deploy_mode="cluster",
            job_state="failed",
        )

    def build_timeline(self, metadata):
        return []

    def collect_logs(self, request, metadata):
        return RuntimeLogEvidence(
            evidence=[
                EvidenceItem(
                    id="ev-router-001",
                    source="executor_logs",
                    severity="high",
                    signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    redacted=True,
                )
            ],
            deploy_mode=metadata.deploy_mode,
        )

    def collect_metrics(self, request, metadata, log_timestamps):
        return RuntimeMetricEvidence()


class SpyRuntimeRouter:
    def __init__(self, provider: StaticRuntimeProvider) -> None:
        self._provider = provider
        self.called_with = None

    def provider_for(self, request):
        self.called_with = request.runtime
        return self._provider
