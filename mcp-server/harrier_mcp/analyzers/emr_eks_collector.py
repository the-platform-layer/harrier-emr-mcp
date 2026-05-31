from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from pydantic import BaseModel, Field

from harrier_mcp.models.investigation import SparkJobState


EksWarningCode = Literal[
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "AWS_ERROR",
]

PERMISSION_ERROR_CODES = {
    "AccessDenied",
    "AccessDeniedException",
    "UnauthorizedOperation",
    "UnrecognizedClientException",
    "ExpiredTokenException",
}
NOT_FOUND_ERROR_CODES = {
    "ResourceNotFoundException",
    "ValidationException",
}


class EksWarning(BaseModel):
    code: EksWarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class EksS3Monitoring(BaseModel):
    log_uri: str | None = None


class EksCloudWatchMonitoring(BaseModel):
    log_group_name: str | None = None
    log_stream_name_prefix: str | None = None


class EksMonitoringConfiguration(BaseModel):
    s3: EksS3Monitoring | None = None
    cloudwatch: EksCloudWatchMonitoring | None = None
    persistent_app_ui: str | None = None
    managed_logs: dict[str, Any] = Field(default_factory=dict)
    container_log_rotation: dict[str, Any] = Field(default_factory=dict)


class EksVirtualClusterDetails(BaseModel):
    account_id: str
    region: str
    virtual_cluster_id: str
    found: bool = True
    name: str | None = None
    arn: str | None = None
    state: str | None = None
    eks_cluster_id: str | None = None
    namespace: str | None = None
    node_label: str | None = None
    created_at: datetime | None = None
    security_configuration_id: str | None = None
    warnings: list[EksWarning] = Field(default_factory=list)


class EksJobRunDetails(BaseModel):
    account_id: str
    region: str
    virtual_cluster_id: str
    job_run_id: str
    found: bool = True
    name: str | None = None
    arn: str | None = None
    execution_role_arn: str | None = None
    state: str | None = None
    state_details: str | None = None
    failure_reason: str | None = None
    normalized_job_state: SparkJobState = "unknown"
    release_label: str | None = None
    created_at: datetime | None = None
    created_by: str | None = None
    finished_at: datetime | None = None
    monitoring_configuration: EksMonitoringConfiguration = Field(
        default_factory=EksMonitoringConfiguration
    )
    retry_policy_configuration: dict[str, Any] = Field(default_factory=dict)
    retry_policy_execution: dict[str, Any] = Field(default_factory=dict)
    job_driver: dict[str, Any] = Field(default_factory=dict)
    warnings: list[EksWarning] = Field(default_factory=list)


class EksJobRunSummary(BaseModel):
    virtual_cluster_id: str
    job_run_id: str
    name: str | None = None
    state: str | None = None
    normalized_job_state: SparkJobState = "unknown"
    release_label: str | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None


class EksJobRunsResult(BaseModel):
    account_id: str
    region: str
    virtual_cluster_id: str
    job_runs: list[EksJobRunSummary] = Field(default_factory=list)
    warnings: list[EksWarning] = Field(default_factory=list)


def create_emr_eks_client(region: str):
    return boto3.client("emr-containers", region_name=region)


class EmrEksCollector:
    def __init__(
        self,
        client: Any | None = None,
        client_factory: Callable[[str], Any] = create_emr_eks_client,
    ) -> None:
        self._client = client
        self._client_factory = client_factory

    def describe_virtual_cluster(
        self,
        account_id: str,
        region: str,
        virtual_cluster_id: str,
    ) -> EksVirtualClusterDetails:
        _validate_account_id(account_id)
        client = self._client_for(region)
        try:
            response = client.describe_virtual_cluster(id=virtual_cluster_id)
        except ClientError as error:
            warning = _warning_from_client_error(error, "DescribeVirtualCluster")
            return EksVirtualClusterDetails(
                account_id=account_id,
                region=region,
                virtual_cluster_id=virtual_cluster_id,
                found=warning.code not in {"NOT_FOUND", "PERMISSION_DENIED"},
                warnings=[warning],
            )

        virtual_cluster = response.get("virtualCluster", {})
        provider = virtual_cluster.get("containerProvider", {})
        eks_info = (provider.get("info") or {}).get("eksInfo") or {}
        return EksVirtualClusterDetails(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster.get("id", virtual_cluster_id),
            name=virtual_cluster.get("name"),
            arn=virtual_cluster.get("arn"),
            state=virtual_cluster.get("state"),
            eks_cluster_id=provider.get("id"),
            namespace=eks_info.get("namespace"),
            node_label=eks_info.get("nodeLabel"),
            created_at=virtual_cluster.get("createdAt"),
            security_configuration_id=virtual_cluster.get("securityConfigurationId"),
        )

    def describe_job_run(
        self,
        account_id: str,
        region: str,
        virtual_cluster_id: str,
        job_run_id: str,
    ) -> EksJobRunDetails:
        _validate_account_id(account_id)
        client = self._client_for(region)
        try:
            response = client.describe_job_run(
                id=job_run_id,
                virtualClusterId=virtual_cluster_id,
            )
        except ClientError as error:
            warning = _warning_from_client_error(error, "DescribeJobRun")
            return EksJobRunDetails(
                account_id=account_id,
                region=region,
                virtual_cluster_id=virtual_cluster_id,
                job_run_id=job_run_id,
                found=warning.code not in {"NOT_FOUND", "PERMISSION_DENIED"},
                warnings=[warning],
            )

        job = response.get("jobRun", {})
        return _job_run_details(
            job,
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
            job_run_id=job_run_id,
        )

    def list_job_runs(
        self,
        account_id: str,
        region: str,
        virtual_cluster_id: str,
        *,
        max_results: int = 10,
    ) -> EksJobRunsResult:
        _validate_account_id(account_id)
        client = self._client_for(region)
        next_token: str | None = None
        job_runs: list[EksJobRunSummary] = []
        warnings: list[EksWarning] = []

        while len(job_runs) < max_results:
            request: dict[str, Any] = {
                "virtualClusterId": virtual_cluster_id,
                "maxResults": min(50, max_results),
            }
            if next_token:
                request["nextToken"] = next_token
            try:
                response = client.list_job_runs(**request)
            except ClientError as error:
                warnings.append(_warning_from_client_error(error, "ListJobRuns"))
                break

            job_runs.extend(
                _job_run_summary(item, virtual_cluster_id)
                for item in response.get("jobRuns", [])
            )
            next_token = response.get("nextToken")
            if not next_token:
                break

        return EksJobRunsResult(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
            job_runs=job_runs[:max_results],
            warnings=warnings,
        )

    def _client_for(self, region: str) -> Any:
        return self._client or self._client_factory(region)


def _job_run_details(
    raw: dict[str, Any],
    *,
    account_id: str,
    region: str,
    virtual_cluster_id: str,
    job_run_id: str,
) -> EksJobRunDetails:
    return EksJobRunDetails(
        account_id=account_id,
        region=region,
        virtual_cluster_id=raw.get("virtualClusterId", virtual_cluster_id),
        job_run_id=raw.get("id", job_run_id),
        name=raw.get("name"),
        arn=raw.get("arn"),
        execution_role_arn=raw.get("executionRoleArn"),
        state=raw.get("state"),
        state_details=raw.get("stateDetails"),
        failure_reason=raw.get("failureReason"),
        normalized_job_state=_job_state(raw.get("state")),
        release_label=raw.get("releaseLabel"),
        created_at=raw.get("createdAt"),
        created_by=raw.get("createdBy"),
        finished_at=raw.get("finishedAt"),
        monitoring_configuration=_monitoring_config(
            raw.get("configurationOverrides", {}).get("monitoringConfiguration", {})
        ),
        retry_policy_configuration=raw.get("retryPolicyConfiguration", {}),
        retry_policy_execution=raw.get("retryPolicyExecution", {}),
        job_driver=raw.get("jobDriver", {}),
    )


def _job_run_summary(raw: dict[str, Any], virtual_cluster_id: str) -> EksJobRunSummary:
    return EksJobRunSummary(
        virtual_cluster_id=raw.get("virtualClusterId", virtual_cluster_id),
        job_run_id=raw.get("id", ""),
        name=raw.get("name"),
        state=raw.get("state"),
        normalized_job_state=_job_state(raw.get("state")),
        release_label=raw.get("releaseLabel"),
        created_at=raw.get("createdAt"),
        finished_at=raw.get("finishedAt"),
    )


def _monitoring_config(raw: dict[str, Any]) -> EksMonitoringConfiguration:
    s3_raw = raw.get("s3MonitoringConfiguration") or {}
    cw_raw = raw.get("cloudWatchMonitoringConfiguration") or {}
    return EksMonitoringConfiguration(
        s3=EksS3Monitoring(log_uri=s3_raw.get("logUri")) if s3_raw else None,
        cloudwatch=EksCloudWatchMonitoring(
            log_group_name=cw_raw.get("logGroupName"),
            log_stream_name_prefix=cw_raw.get("logStreamNamePrefix"),
        )
        if cw_raw
        else None,
        persistent_app_ui=raw.get("persistentAppUI"),
        managed_logs=raw.get("managedLogs", {}),
        container_log_rotation=raw.get("containerLogRotationConfiguration", {}),
    )


def _job_state(state: str | None) -> SparkJobState:
    if state in {"PENDING", "SUBMITTED", "RUNNING", "CANCEL_PENDING"}:
        return "running"
    if state == "COMPLETED":
        return "completed"
    if state in {"FAILED", "CANCELLED"}:
        return "failed"
    return "unknown"


def _validate_account_id(account_id: str) -> None:
    if not account_id.isdigit() or len(account_id) != 12:
        raise ValueError("account_id must be a 12-digit AWS account id")


def _warning_from_client_error(error: ClientError, operation: str) -> EksWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return EksWarning(code="PERMISSION_DENIED", message=message, operation=operation)
    if code in NOT_FOUND_ERROR_CODES:
        return EksWarning(code="NOT_FOUND", message=message, operation=operation)
    return EksWarning(code="AWS_ERROR", message=f"{code}: {message}", operation=operation)
