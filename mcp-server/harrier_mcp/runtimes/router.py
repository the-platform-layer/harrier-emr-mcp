from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from harrier_mcp.analyzers.cloudwatch_log_collector import CloudWatchLogCollector
from harrier_mcp.analyzers.cloudwatch_metrics import CloudWatchMetricsCollector
from harrier_mcp.analyzers.emr_collector import EMRCollector
from harrier_mcp.analyzers.emr_eks_collector import EmrEksCollector
from harrier_mcp.analyzers.emr_serverless_collector import EmrServerlessCollector
from harrier_mcp.analyzers.emr_serverless_metrics import EmrServerlessMetricsCollector
from harrier_mcp.analyzers.kubernetes_diagnostics import KubernetesDiagnosticsCollector
from harrier_mcp.analyzers.s3_log_source_collector import S3LogSourceCollector
from harrier_mcp.analyzers.s3_log_collector import S3LogCollector
from harrier_mcp.models.investigation import InvestigationInput, SparkRuntime
from harrier_mcp.runtimes.base import RuntimeJobMetadata, RuntimeLogEvidence, RuntimeMetricEvidence
from harrier_mcp.runtimes.emr_ec2 import EmrEc2Provider
from harrier_mcp.runtimes.emr_eks import EmrEksProvider
from harrier_mcp.runtimes.emr_serverless import EmrServerlessProvider


@dataclass
class PendingRuntimeProvider:
    runtime: SparkRuntime
    warning: str = field(init=False)

    def __post_init__(self) -> None:
        self.warning = (
            f"Runtime {self.runtime} target validation is available, but runtime-specific "
            "collectors are not implemented yet."
        )

    def collect_job_metadata(self, request: InvestigationInput) -> RuntimeJobMetadata:
        return RuntimeJobMetadata(
            runtime=self.runtime,
            deploy_mode=request.deploy_mode,
            job_state=request.job_state,
            warnings=[self.warning],
        )

    def build_timeline(self, metadata: RuntimeJobMetadata) -> list[dict]:
        return []

    def collect_logs(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
    ) -> RuntimeLogEvidence:
        return RuntimeLogEvidence(deploy_mode=metadata.deploy_mode)

    def collect_metrics(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
        log_timestamps,
    ) -> RuntimeMetricEvidence:
        return RuntimeMetricEvidence()


class RuntimeRouter:
    def __init__(self, providers: dict[SparkRuntime, Any]) -> None:
        self._providers = providers

    @classmethod
    def from_collectors(
        cls,
        *,
        emr_collector: EMRCollector | Any | None = None,
        s3_log_collector: S3LogCollector | Any | None = None,
        cloudwatch_collector: CloudWatchMetricsCollector | Any | None = None,
        serverless_collector: EmrServerlessCollector | Any | None = None,
        s3_log_source_collector: S3LogSourceCollector | Any | None = None,
        cloudwatch_log_collector: CloudWatchLogCollector | Any | None = None,
        serverless_metric_collector: EmrServerlessMetricsCollector | Any | None = None,
        eks_collector: EmrEksCollector | Any | None = None,
        kubernetes_collector: KubernetesDiagnosticsCollector | Any | None = None,
    ) -> "RuntimeRouter":
        return cls(
            {
                "emr_ec2": EmrEc2Provider(
                    emr_collector=emr_collector,
                    s3_log_collector=s3_log_collector,
                    cloudwatch_collector=cloudwatch_collector,
                ),
                "emr_serverless": EmrServerlessProvider(
                    serverless_collector=serverless_collector,
                    s3_log_source_collector=s3_log_source_collector,
                    cloudwatch_log_collector=cloudwatch_log_collector,
                    serverless_metric_collector=serverless_metric_collector,
                ),
                "emr_eks": EmrEksProvider(
                    eks_collector=eks_collector,
                    s3_log_source_collector=s3_log_source_collector,
                    cloudwatch_log_collector=cloudwatch_log_collector,
                    kubernetes_collector=kubernetes_collector,
                ),
            }
        )

    def provider_for(self, request: InvestigationInput):
        try:
            return self._providers[request.runtime]
        except KeyError as error:  # pragma: no cover - runtime validation prevents this.
            raise ValueError(f"Unsupported runtime: {request.runtime}") from error
