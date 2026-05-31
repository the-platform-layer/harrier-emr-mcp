from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from pydantic import BaseModel, Field

from harrier_mcp.models.investigation import SparkJobState


ServerlessWarningCode = Literal[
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


class ServerlessWarning(BaseModel):
    code: ServerlessWarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class ServerlessS3Monitoring(BaseModel):
    log_uri: str | None = None
    encryption_key_arn: str | None = None


class ServerlessCloudWatchLogging(BaseModel):
    enabled: bool = False
    log_group_name: str | None = None
    log_stream_name_prefix: str | None = None
    encryption_key_arn: str | None = None
    log_types: dict[str, list[str]] = Field(default_factory=dict)


class ServerlessMonitoringConfiguration(BaseModel):
    s3: ServerlessS3Monitoring | None = None
    cloudwatch: ServerlessCloudWatchLogging | None = None


class ServerlessApplicationDetails(BaseModel):
    account_id: str
    region: str
    application_id: str
    found: bool = True
    name: str | None = None
    arn: str | None = None
    release_label: str | None = None
    application_type: str | None = None
    state: str | None = None
    state_details: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    monitoring_configuration: ServerlessMonitoringConfiguration = Field(
        default_factory=ServerlessMonitoringConfiguration
    )
    warnings: list[ServerlessWarning] = Field(default_factory=list)


class ServerlessJobRunAttempt(BaseModel):
    application_id: str
    job_run_id: str
    attempt: int | None = None
    state: str | None = None
    state_details: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ServerlessJobRunDetails(BaseModel):
    account_id: str
    region: str
    application_id: str
    job_run_id: str
    found: bool = True
    name: str | None = None
    arn: str | None = None
    execution_role: str | None = None
    state: str | None = None
    state_details: str | None = None
    normalized_job_state: SparkJobState = "unknown"
    release_label: str | None = None
    attempt: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    attempt_created_at: datetime | None = None
    attempt_updated_at: datetime | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    queued_duration_milliseconds: int | None = None
    monitoring_configuration: ServerlessMonitoringConfiguration = Field(
        default_factory=ServerlessMonitoringConfiguration
    )
    retry_policy: dict[str, Any] = Field(default_factory=dict)
    warnings: list[ServerlessWarning] = Field(default_factory=list)


class ServerlessJobRunAttemptsResult(BaseModel):
    account_id: str
    region: str
    application_id: str
    job_run_id: str
    attempts: list[ServerlessJobRunAttempt] = Field(default_factory=list)
    warnings: list[ServerlessWarning] = Field(default_factory=list)


def create_emr_serverless_client(region: str):
    return boto3.client("emr-serverless", region_name=region)


class EmrServerlessCollector:
    def __init__(
        self,
        client: Any | None = None,
        client_factory: Callable[[str], Any] = create_emr_serverless_client,
    ) -> None:
        self._client = client
        self._client_factory = client_factory

    def get_application(
        self,
        account_id: str,
        region: str,
        application_id: str,
    ) -> ServerlessApplicationDetails:
        _validate_account_id(account_id)
        client = self._client_for(region)
        try:
            response = client.get_application(applicationId=application_id)
        except ClientError as error:
            warning = _warning_from_client_error(error, "GetApplication")
            return ServerlessApplicationDetails(
                account_id=account_id,
                region=region,
                application_id=application_id,
                found=warning.code not in {"NOT_FOUND", "PERMISSION_DENIED"},
                warnings=[warning],
            )

        app = response.get("application", {})
        return ServerlessApplicationDetails(
            account_id=account_id,
            region=region,
            application_id=app.get("applicationId", application_id),
            name=app.get("name"),
            arn=app.get("arn"),
            release_label=app.get("releaseLabel"),
            application_type=app.get("type"),
            state=app.get("state"),
            state_details=app.get("stateDetails"),
            created_at=app.get("createdAt"),
            updated_at=app.get("updatedAt"),
            monitoring_configuration=_monitoring_config(app.get("monitoringConfiguration", {})),
        )

    def get_job_run(
        self,
        account_id: str,
        region: str,
        application_id: str,
        job_run_id: str,
        *,
        attempt: int | None = None,
    ) -> ServerlessJobRunDetails:
        _validate_account_id(account_id)
        client = self._client_for(region)
        request: dict[str, Any] = {"applicationId": application_id, "jobRunId": job_run_id}
        if attempt is not None:
            request["attempt"] = attempt
        try:
            response = client.get_job_run(**request)
        except ClientError as error:
            warning = _warning_from_client_error(error, "GetJobRun")
            return ServerlessJobRunDetails(
                account_id=account_id,
                region=region,
                application_id=application_id,
                job_run_id=job_run_id,
                found=warning.code not in {"NOT_FOUND", "PERMISSION_DENIED"},
                warnings=[warning],
            )

        job = response.get("jobRun", {})
        return ServerlessJobRunDetails(
            account_id=account_id,
            region=region,
            application_id=job.get("applicationId", application_id),
            job_run_id=job.get("jobRunId", job_run_id),
            name=job.get("name"),
            arn=job.get("arn"),
            execution_role=job.get("executionRole"),
            state=job.get("state"),
            state_details=job.get("stateDetails"),
            normalized_job_state=_job_state(job.get("state")),
            release_label=job.get("releaseLabel"),
            attempt=job.get("attempt"),
            created_at=job.get("createdAt"),
            updated_at=job.get("updatedAt"),
            attempt_created_at=job.get("attemptCreatedAt"),
            attempt_updated_at=job.get("attemptUpdatedAt"),
            started_at=job.get("startedAt"),
            ended_at=job.get("endedAt"),
            queued_duration_milliseconds=job.get("queuedDurationMilliseconds"),
            monitoring_configuration=_monitoring_config(
                job.get("configurationOverrides", {}).get("monitoringConfiguration", {})
            ),
            retry_policy=job.get("retryPolicy", {}),
        )

    def list_job_run_attempts(
        self,
        account_id: str,
        region: str,
        application_id: str,
        job_run_id: str,
        *,
        max_attempts: int = 25,
    ) -> ServerlessJobRunAttemptsResult:
        _validate_account_id(account_id)
        client = self._client_for(region)
        next_token: str | None = None
        attempts: list[ServerlessJobRunAttempt] = []
        warnings: list[ServerlessWarning] = []

        while len(attempts) < max_attempts:
            request = {
                "applicationId": application_id,
                "jobRunId": job_run_id,
                "maxResults": min(50, max_attempts),
            }
            if next_token:
                request["nextToken"] = next_token
            try:
                response = client.list_job_run_attempts(**request)
            except ClientError as error:
                warnings.append(_warning_from_client_error(error, "ListJobRunAttempts"))
                break

            attempts.extend(
                _attempt_summary(item, application_id, job_run_id)
                for item in response.get("jobRunAttempts", [])
            )
            next_token = response.get("nextToken")
            if not next_token:
                break

        return ServerlessJobRunAttemptsResult(
            account_id=account_id,
            region=region,
            application_id=application_id,
            job_run_id=job_run_id,
            attempts=attempts[:max_attempts],
            warnings=warnings,
        )

    def _client_for(self, region: str) -> Any:
        return self._client or self._client_factory(region)


def _monitoring_config(raw: dict[str, Any]) -> ServerlessMonitoringConfiguration:
    s3_raw = raw.get("s3MonitoringConfiguration") or {}
    cw_raw = raw.get("cloudWatchLoggingConfiguration") or {}
    return ServerlessMonitoringConfiguration(
        s3=ServerlessS3Monitoring(
            log_uri=s3_raw.get("logUri"),
            encryption_key_arn=s3_raw.get("encryptionKeyArn"),
        )
        if s3_raw
        else None,
        cloudwatch=ServerlessCloudWatchLogging(
            enabled=bool(cw_raw.get("enabled", False)),
            log_group_name=cw_raw.get("logGroupName"),
            log_stream_name_prefix=cw_raw.get("logStreamNamePrefix"),
            encryption_key_arn=cw_raw.get("encryptionKeyArn"),
            log_types=cw_raw.get("logTypes", {}),
        )
        if cw_raw
        else None,
    )


def _attempt_summary(
    raw: dict[str, Any],
    application_id: str,
    job_run_id: str,
) -> ServerlessJobRunAttempt:
    return ServerlessJobRunAttempt(
        application_id=raw.get("applicationId", application_id),
        job_run_id=raw.get("id", job_run_id),
        attempt=raw.get("attempt"),
        state=raw.get("state"),
        state_details=raw.get("stateDetails"),
        created_at=raw.get("createdAt"),
        updated_at=raw.get("updatedAt"),
    )


def _job_state(state: str | None) -> SparkJobState:
    if state in {"SUBMITTED", "PENDING", "SCHEDULED", "RUNNING", "QUEUED"}:
        return "running"
    if state == "SUCCESS":
        return "completed"
    if state in {"FAILED", "CANCELLING", "CANCELLED"}:
        return "failed"
    return "unknown"


def _validate_account_id(account_id: str) -> None:
    if not account_id.isdigit() or len(account_id) != 12:
        raise ValueError("account_id must be a 12-digit AWS account id")


def _warning_from_client_error(error: ClientError, operation: str) -> ServerlessWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return ServerlessWarning(code="PERMISSION_DENIED", message=message, operation=operation)
    if code in NOT_FOUND_ERROR_CODES:
        return ServerlessWarning(code="NOT_FOUND", message=message, operation=operation)
    return ServerlessWarning(code="AWS_ERROR", message=f"{code}: {message}", operation=operation)
