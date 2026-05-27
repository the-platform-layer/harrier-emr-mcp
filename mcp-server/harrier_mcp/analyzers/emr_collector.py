"""Amazon EMR metadata collector.

Slice 4 keeps this collector intentionally narrow: it reads cluster and step
metadata, normalizes the fields Harrier needs, and returns warnings for
recoverable AWS errors instead of crashing the investigation flow.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from pydantic import BaseModel, Field

from harrier_mcp.models.investigation import SparkDeployMode, SparkJobState


WarningCode = Literal[
    "MISSING_STEP_ID",
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "AWS_ERROR",
    "APPLICATION_ID_UNAVAILABLE",
]

PERMISSION_ERROR_CODES = {
    "AccessDenied",
    "AccessDeniedException",
    "UnauthorizedOperation",
    "UnrecognizedClientException",
    "ExpiredTokenException",
}
NOT_FOUND_ERROR_CODES = {
    "InvalidRequestException",
    "ResourceNotFoundException",
    "ClusterNotFound",
    "StepNotFound",
}
APPLICATION_ID_RE = re.compile(r"application_\d+_\d+")


class CollectorWarning(BaseModel):
    code: WarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class Timeline(BaseModel):
    creation: datetime | None = None
    ready: datetime | None = None
    start: datetime | None = None
    end: datetime | None = None


class StatusSummary(BaseModel):
    state: str | None = None
    reason_code: str | None = None
    reason_message: str | None = None
    timeline: Timeline = Field(default_factory=Timeline)


class FailureDetails(BaseModel):
    reason: str | None = None
    message: str | None = None
    log_file: str | None = None


class ApplicationSummary(BaseModel):
    name: str
    version: str | None = None


class InstanceGroupSummary(BaseModel):
    id: str | None = None
    name: str | None = None
    group_type: str | None = None
    market: str | None = None
    instance_type: str | None = None
    requested_count: int = 0
    running_count: int = 0
    state: str | None = None


class InstanceSummary(BaseModel):
    requested_count: int = 0
    running_count: int = 0
    instance_groups: list[InstanceGroupSummary] = Field(default_factory=list)


class ClusterDetails(BaseModel):
    account_id: str
    region: str
    cluster_id: str
    found: bool = True
    name: str | None = None
    status: StatusSummary = Field(default_factory=StatusSummary)
    release_label: str | None = None
    applications: list[ApplicationSummary] = Field(default_factory=list)
    log_uri: str | None = None
    instance_collection_type: str | None = None
    instance_summary: InstanceSummary = Field(default_factory=InstanceSummary)
    warnings: list[CollectorWarning] = Field(default_factory=list)


class StepDetails(BaseModel):
    account_id: str
    region: str
    cluster_id: str
    step_id: str | None
    found: bool = True
    name: str | None = None
    status: StatusSummary = Field(default_factory=StatusSummary)
    action_on_failure: str | None = None
    jar: str | None = None
    main_class: str | None = None
    args: list[str] = Field(default_factory=list)
    failure_details: FailureDetails | None = None
    inferred_deploy_mode: SparkDeployMode = "unknown"
    application_id: str | None = None
    job_state: SparkJobState = "unknown"
    warnings: list[CollectorWarning] = Field(default_factory=list)


class RecentStepsResult(BaseModel):
    account_id: str
    region: str
    cluster_id: str
    steps: list[StepDetails] = Field(default_factory=list)
    warnings: list[CollectorWarning] = Field(default_factory=list)


def create_emr_client(region: str):
    return boto3.client("emr", region_name=region)


class EMRCollector:
    def __init__(
        self,
        client: Any | None = None,
        client_factory: Callable[[str], Any] = create_emr_client,
    ) -> None:
        self._client = client
        self._client_factory = client_factory

    def get_cluster_details(self, account_id: str, region: str, cluster_id: str) -> ClusterDetails:
        _validate_account_id(account_id)
        client = self._client_for(region)
        warnings: list[CollectorWarning] = []

        try:
            response = client.describe_cluster(ClusterId=cluster_id)
        except ClientError as error:
            warning = _warning_from_client_error(error, "DescribeCluster")
            return ClusterDetails(
                account_id=account_id,
                region=region,
                cluster_id=cluster_id,
                found=warning.code not in {"NOT_FOUND", "PERMISSION_DENIED"},
                warnings=[warning],
            )

        cluster = response.get("Cluster", {})
        instance_summary = self._instance_summary(client, cluster_id, warnings)
        return ClusterDetails(
            account_id=account_id,
            region=region,
            cluster_id=cluster.get("Id", cluster_id),
            found=True,
            name=cluster.get("Name"),
            status=_status_summary(cluster.get("Status", {})),
            release_label=cluster.get("ReleaseLabel"),
            applications=[
                ApplicationSummary(name=app["Name"], version=app.get("Version"))
                for app in cluster.get("Applications", [])
                if app.get("Name")
            ],
            log_uri=cluster.get("LogUri"),
            instance_collection_type=cluster.get("InstanceCollectionType"),
            instance_summary=instance_summary,
            warnings=warnings,
        )

    def get_step_details(
        self,
        account_id: str,
        region: str,
        cluster_id: str,
        step_id: str | None,
    ) -> StepDetails:
        _validate_account_id(account_id)
        if not step_id:
            return StepDetails(
                account_id=account_id,
                region=region,
                cluster_id=cluster_id,
                step_id=None,
                found=False,
                warnings=[
                    CollectorWarning(
                        code="MISSING_STEP_ID",
                        message="No EMR step id was provided; step metadata was not collected.",
                        operation="DescribeStep",
                    )
                ],
            )

        client = self._client_for(region)
        try:
            response = client.describe_step(ClusterId=cluster_id, StepId=step_id)
        except ClientError as error:
            warning = _warning_from_client_error(error, "DescribeStep")
            return StepDetails(
                account_id=account_id,
                region=region,
                cluster_id=cluster_id,
                step_id=step_id,
                found=warning.code not in {"NOT_FOUND", "PERMISSION_DENIED"},
                warnings=[warning],
            )

        return _step_details_from_emr_step(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            step=response.get("Step", {}),
            fallback_step_id=step_id,
        )

    def list_recent_steps(
        self,
        account_id: str,
        region: str,
        cluster_id: str,
        max_steps: int = 10,
    ) -> RecentStepsResult:
        _validate_account_id(account_id)
        client = self._client_for(region)
        marker: str | None = None
        steps: list[StepDetails] = []
        warnings: list[CollectorWarning] = []

        while len(steps) < max_steps:
            request = {"ClusterId": cluster_id}
            if marker:
                request["Marker"] = marker
            try:
                response = client.list_steps(**request)
            except ClientError as error:
                warnings.append(_warning_from_client_error(error, "ListSteps"))
                break

            for step in response.get("Steps", []):
                steps.append(
                    _step_details_from_emr_step(
                        account_id=account_id,
                        region=region,
                        cluster_id=cluster_id,
                        step=step,
                        fallback_step_id=step.get("Id"),
                    )
                )
                if len(steps) >= max_steps:
                    break

            marker = response.get("Marker")
            if not marker:
                break

        return RecentStepsResult(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            steps=steps,
            warnings=warnings,
        )

    def _instance_summary(
        self,
        client: Any,
        cluster_id: str,
        warnings: list[CollectorWarning],
    ) -> InstanceSummary:
        marker: str | None = None
        groups: list[InstanceGroupSummary] = []

        while True:
            request = {"ClusterId": cluster_id}
            if marker:
                request["Marker"] = marker
            try:
                response = client.list_instance_groups(**request)
            except ClientError as error:
                warnings.append(_warning_from_client_error(error, "ListInstanceGroups"))
                break

            for group in response.get("InstanceGroups", []):
                groups.append(
                    InstanceGroupSummary(
                        id=group.get("Id"),
                        name=group.get("Name"),
                        group_type=group.get("InstanceGroupType"),
                        market=group.get("Market"),
                        instance_type=group.get("InstanceType"),
                        requested_count=group.get("RequestedInstanceCount", 0),
                        running_count=group.get("RunningInstanceCount", 0),
                        state=(group.get("Status") or {}).get("State"),
                    )
                )

            marker = response.get("Marker")
            if not marker:
                break

        return InstanceSummary(
            requested_count=sum(group.requested_count for group in groups),
            running_count=sum(group.running_count for group in groups),
            instance_groups=groups,
        )

    def _client_for(self, region: str) -> Any:
        return self._client or self._client_factory(region)


def infer_spark_deploy_mode(args: list[str]) -> SparkDeployMode:
    normalized = [str(arg).strip() for arg in args if str(arg).strip()]

    for index, arg in enumerate(normalized):
        lower = arg.lower()
        if lower == "--deploy-mode" and index + 1 < len(normalized):
            return _normalize_deploy_mode(normalized[index + 1])
        if lower.startswith("--deploy-mode="):
            return _normalize_deploy_mode(arg.split("=", 1)[1])

    for index, arg in enumerate(normalized):
        lower = arg.lower()
        if lower == "--conf" and index + 1 < len(normalized):
            maybe_mode = _deploy_mode_from_conf(normalized[index + 1])
            if maybe_mode != "unknown":
                return maybe_mode
        maybe_mode = _deploy_mode_from_conf(arg)
        if maybe_mode != "unknown":
            return maybe_mode

    return "unknown"


def _step_details_from_emr_step(
    account_id: str,
    region: str,
    cluster_id: str,
    step: dict[str, Any],
    fallback_step_id: str | None,
) -> StepDetails:
    config = step.get("Config") or {}
    status = _status_summary(step.get("Status", {}))
    args = [str(arg) for arg in config.get("Args", [])]
    failure = (step.get("Status") or {}).get("FailureDetails")
    application_id = _extract_application_id(args, failure)
    warnings = []
    job_state = _job_state_from_step_state(status.state)

    if job_state == "running" and application_id is None:
        warnings.append(
            CollectorWarning(
                code="APPLICATION_ID_UNAVAILABLE",
                message=(
                    "EMR step metadata does not expose the active YARN application id; "
                    "log or YARN collection is required."
                ),
                operation="DescribeStep",
            )
        )

    return StepDetails(
        account_id=account_id,
        region=region,
        cluster_id=cluster_id,
        step_id=step.get("Id", fallback_step_id),
        found=True,
        name=step.get("Name"),
        status=status,
        action_on_failure=step.get("ActionOnFailure"),
        jar=config.get("Jar"),
        main_class=config.get("MainClass"),
        args=args,
        failure_details=_failure_details(failure),
        inferred_deploy_mode=infer_spark_deploy_mode(args),
        application_id=application_id,
        job_state=job_state,
        warnings=warnings,
    )


def _status_summary(status: dict[str, Any]) -> StatusSummary:
    reason = status.get("StateChangeReason") or {}
    return StatusSummary(
        state=status.get("State"),
        reason_code=reason.get("Code"),
        reason_message=reason.get("Message"),
        timeline=_timeline(status.get("Timeline") or {}),
    )


def _timeline(timeline: dict[str, Any]) -> Timeline:
    return Timeline(
        creation=timeline.get("CreationDateTime"),
        ready=timeline.get("ReadyDateTime"),
        start=timeline.get("StartDateTime"),
        end=timeline.get("EndDateTime"),
    )


def _failure_details(failure: dict[str, Any] | None) -> FailureDetails | None:
    if not failure:
        return None
    return FailureDetails(
        reason=failure.get("Reason"),
        message=failure.get("Message"),
        log_file=failure.get("LogFile"),
    )


def _warning_from_client_error(error: ClientError, operation: str) -> CollectorWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return CollectorWarning(
            code="PERMISSION_DENIED",
            message=message,
            operation=operation,
        )
    if code in NOT_FOUND_ERROR_CODES and _looks_not_found(message):
        return CollectorWarning(
            code="NOT_FOUND",
            message=message,
            operation=operation,
        )
    return CollectorWarning(
        code="AWS_ERROR",
        message=f"{code}: {message}",
        operation=operation,
    )


def _looks_not_found(message: str) -> bool:
    lower = message.lower()
    return any(token in lower for token in ("not found", "does not exist", "no cluster", "no step"))


def _normalize_deploy_mode(value: str) -> SparkDeployMode:
    lower = value.strip().lower()
    if lower in {"client", "cluster"}:
        return lower  # type: ignore[return-value]
    return "unknown"


def _deploy_mode_from_conf(value: str) -> SparkDeployMode:
    if "=" not in value:
        return "unknown"
    key, raw_mode = value.split("=", 1)
    if key.strip().lower() != "spark.submit.deploymode":
        return "unknown"
    return _normalize_deploy_mode(raw_mode)


def _extract_application_id(args: list[str], failure: dict[str, Any] | None) -> str | None:
    search_values = list(args)
    if failure:
        search_values.extend(str(value) for value in failure.values() if value)

    for value in search_values:
        match = APPLICATION_ID_RE.search(value)
        if match:
            return match.group(0)
    return None


def _job_state_from_step_state(state: str | None) -> SparkJobState:
    if state in {"PENDING", "RUNNING", "CANCEL_PENDING"}:
        return "running"
    if state == "COMPLETED":
        return "completed"
    if state in {"CANCELLED", "FAILED", "INTERRUPTED"}:
        return "failed"
    return "unknown"


def _validate_account_id(account_id: str) -> None:
    if not re.fullmatch(r"\d{12}", account_id):
        raise ValueError("account_id must be a 12 digit AWS account id")
