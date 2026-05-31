from datetime import datetime, timedelta, timezone

import boto3
from botocore.stub import Stubber

from harrier_mcp.analyzers.emr_serverless_metrics import (
    EMR_SERVERLESS_METRIC_PERIOD_SECONDS,
    EMR_SERVERLESS_NAMESPACE,
    SERVERLESS_METRIC_SPECS,
    EmrServerlessMetricsCollector,
)
from harrier_mcp.analyzers.log_classifier import classify_evidence
from harrier_mcp.models.investigation import TimeWindow


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
APPLICATION_ID = "00f1app"
APPLICATION_NAME = "harrier-serverless"
JOB_RUN_ID = "00f1job"
JOB_NAME = "daily-orders"
START = datetime(2026, 5, 30, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 30, 1, 10, tzinfo=timezone.utc)


def cloudwatch_client():
    return boto3.client(
        "cloudwatch",
        region_name=REGION,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
    )


def test_collect_serverless_metrics_derives_resource_pressure_evidence():
    client = cloudwatch_client()
    stubber = Stubber(client)
    _add_metric_responses(
        stubber,
        {
            "RunningJobs": [1, 1],
            "PendingCreationWorkerCount": [0, 2],
            "WorkerCpuAllocated": [10, 10],
            "WorkerCpuUsed": [8, 9.5],
            "WorkerMemoryAllocated": [40, 40],
            "WorkerMemoryUsed": [10, 12],
            "WorkerEphemeralStorageAllocated": [100, 100],
            "WorkerEphemeralStorageUsed": [20, 25],
            "WorkerStorageReadBytes": [1000, 2000],
            "WorkerStorageWriteBytes": [0, 0],
        },
    )

    with stubber:
        result = EmrServerlessMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
            JOB_RUN_ID,
            TimeWindow(start=START, end=END),
            application_name=APPLICATION_NAME,
            job_name=JOB_NAME,
            log_timestamps=[START + timedelta(minutes=3), END + timedelta(minutes=5)],
        )

    assert result.namespace == EMR_SERVERLESS_NAMESPACE
    assert result.period_seconds == EMR_SERVERLESS_METRIC_PERIOD_SECONDS
    assert len(result.metrics) == len(SERVERLESS_METRIC_SPECS)
    assert _metric(result.metrics, "WorkerCpuUsed").maximum == 9.5
    assert result.flags.worker_creation_pending_possible is True
    assert result.flags.cpu_saturation_possible is True
    assert result.flags.running_job_resource_pressure_possible is True
    assert result.flags.running_job_data_delay_possible is False
    assert {item.source for item in result.evidence} == {"metrics"}
    assert any("running job resource delay" in item.signal for item in result.evidence)
    assert classify_evidence(result.evidence).primary_finding.category == (
        "RUNNING_JOB_RESOURCE_DELAY"
    )
    assert result.correlated_log_timestamps == [START + timedelta(minutes=3)]
    assert result.warnings == []


def test_collect_serverless_metrics_derives_data_delay_without_resource_pressure():
    client = cloudwatch_client()
    stubber = Stubber(client)
    _add_metric_responses(
        stubber,
        {
            "RunningJobs": [1, 1],
            "PendingCreationWorkerCount": [0, 0],
            "WorkerCpuAllocated": [10, 10],
            "WorkerCpuUsed": [2, 3],
            "WorkerMemoryAllocated": [40, 40],
            "WorkerMemoryUsed": [8, 9],
            "WorkerEphemeralStorageAllocated": [100, 100],
            "WorkerEphemeralStorageUsed": [10, 12],
            "WorkerStorageReadBytes": [5000, 9000],
            "WorkerStorageWriteBytes": [200, 250],
        },
    )

    with stubber:
        result = EmrServerlessMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
            JOB_RUN_ID,
            TimeWindow(start=START, end=END),
            application_name=APPLICATION_NAME,
            job_name=JOB_NAME,
        )

    assert result.flags.job_active is True
    assert result.flags.running_job_resource_pressure_possible is False
    assert result.flags.running_job_data_delay_possible is True
    assert result.evidence[-1].signal.startswith(
        "EMR Serverless metrics indicate a possible running job data delay"
    )
    assert classify_evidence(result.evidence).primary_finding.category == "RUNNING_JOB_DATA_DELAY"


def test_missing_serverless_metric_data_adds_recoverable_warnings():
    client = cloudwatch_client()
    stubber = Stubber(client)
    _add_metric_responses(stubber, {spec.name: [] for spec in SERVERLESS_METRIC_SPECS})

    with stubber:
        result = EmrServerlessMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
            JOB_RUN_ID,
            TimeWindow(start=START, end=END),
            application_name=APPLICATION_NAME,
            job_name=JOB_NAME,
        )

    assert all(metric.missing for metric in result.metrics)
    assert {warning.code for warning in result.warnings} == {"MISSING_METRIC_DATA"}
    assert len(result.warnings) == len(SERVERLESS_METRIC_SPECS)
    assert result.evidence == []


def test_serverless_metric_permission_failure_is_recoverable_warning():
    client = cloudwatch_client()
    stubber = Stubber(client)
    first, *rest = SERVERLESS_METRIC_SPECS
    stubber.add_client_error(
        "get_metric_statistics",
        service_error_code="AccessDeniedException",
        service_message="User is not authorized",
        http_status_code=403,
        expected_params=_expected_params(first),
    )
    _add_metric_responses(stubber, {spec.name: [] for spec in rest}, specs=rest)

    with stubber:
        result = EmrServerlessMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
            JOB_RUN_ID,
            TimeWindow(start=START, end=END),
            application_name=APPLICATION_NAME,
            job_name=JOB_NAME,
        )

    assert result.metrics[0].metric_name == first.name
    assert result.metrics[0].missing is True
    assert result.warnings[0].code == "PERMISSION_DENIED"
    assert result.warnings[0].operation == f"GetMetricStatistics:{first.name}"


def test_invalid_time_window_returns_warning_without_cloudwatch_call():
    result = EmrServerlessMetricsCollector(client=cloudwatch_client()).collect_metrics(
        ACCOUNT_ID,
        REGION,
        APPLICATION_ID,
        JOB_RUN_ID,
        TimeWindow(start=END, end=START),
        application_name=APPLICATION_NAME,
        job_name=JOB_NAME,
    )

    assert result.metrics == []
    assert result.warnings[0].code == "INVALID_TIME_WINDOW"
    assert result.flags.running_job_resource_pressure_possible is False


def _add_metric_responses(
    stubber: Stubber,
    values_by_metric: dict[str, list[float]],
    *,
    specs=SERVERLESS_METRIC_SPECS,
) -> None:
    for spec in specs:
        values = values_by_metric[spec.name]
        datapoints = [
            {
                "Timestamp": START + timedelta(minutes=index),
                spec.statistic: value,
                "Unit": spec.unit,
            }
            for index, value in enumerate(values)
        ]
        stubber.add_response(
            "get_metric_statistics",
            {
                "Label": spec.name,
                "Datapoints": datapoints,
            },
            _expected_params(spec),
        )


def _expected_params(spec):
    return {
        "Namespace": EMR_SERVERLESS_NAMESPACE,
        "MetricName": spec.name,
        "Dimensions": _expected_dimensions(spec),
        "StartTime": START,
        "EndTime": END,
        "Period": EMR_SERVERLESS_METRIC_PERIOD_SECONDS,
        "Statistics": [spec.statistic],
    }


def _expected_dimensions(spec):
    dimensions = [
        {"Name": "ApplicationId", "Value": APPLICATION_ID},
        {"Name": "ApplicationName", "Value": APPLICATION_NAME},
    ]
    if spec.dimension_set == "job_worker":
        dimensions = [
            {"Name": "JobId", "Value": JOB_RUN_ID},
            {"Name": "JobName", "Value": JOB_NAME},
            *dimensions,
        ]
    if spec.dimension_set in {"application_worker", "job_worker"}:
        dimensions.extend(
            [
                {"Name": "WorkerType", "Value": "SPARK_EXECUTORS"},
                {"Name": "CapacityAllocationType", "Value": "OnDemandCapacity"},
            ]
        )
    return dimensions


def _metric(metrics, name):
    return next(metric for metric in metrics if metric.metric_name == name)
