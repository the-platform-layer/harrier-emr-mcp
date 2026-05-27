from datetime import datetime, timedelta, timezone

import boto3
from botocore.stub import Stubber

from harrier_mcp.analyzers.cloudwatch_metrics import (
    EMR_METRIC_PERIOD_SECONDS,
    EMR_NAMESPACE,
    METRIC_SPECS,
    CloudWatchMetricsCollector,
)
from harrier_mcp.models.investigation import TimeWindow


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
CLUSTER_ID = "j-1234567890ABC"
START = datetime(2026, 5, 27, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 27, 1, 20, tzinfo=timezone.utc)


def cloudwatch_client():
    return boto3.client(
        "cloudwatch",
        region_name=REGION,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
    )


def test_collect_metrics_derives_resource_pressure_flags_and_evidence():
    client = cloudwatch_client()
    stubber = Stubber(client)
    _add_metric_responses(
        stubber,
        {
            "IsIdle": [0, 0, 0],
            "AppsRunning": [1, 1, 1],
            "AppsPending": [0, 0, 0],
            "ContainerPending": [0, 4, 2],
            "YARNMemoryAvailablePercentage": [18, 8, 10],
            "HDFSUtilization": [30, 34, 35],
            "MRUnhealthyNodes": [0, 1, 1],
            "MRLostNodes": [0, 0, 0],
            "TotalLoad": [2, 5, 6],
        },
    )

    with stubber:
        result = CloudWatchMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            TimeWindow(start=START, end=END),
            log_timestamps=[START + timedelta(minutes=5), END + timedelta(minutes=10)],
        )

    yarn_memory = _metric(result.metrics, "YARNMemoryAvailablePercentage")
    total_load = _metric(result.metrics, "TotalLoad")

    assert result.period_seconds == EMR_METRIC_PERIOD_SECONDS
    assert len(result.metrics) == len(METRIC_SPECS)
    assert yarn_memory.minimum == 8
    assert total_load.trend == "rising"
    assert result.flags.cluster_idle is False
    assert result.flags.pending_containers_possible is True
    assert result.flags.high_yarn_memory_possible is True
    assert result.flags.node_health_issue_possible is True
    assert result.flags.running_job_resource_pressure_possible is True
    assert result.flags.running_job_data_delay_possible is False
    assert {item.source for item in result.evidence} == {"metrics"}
    assert any(item.severity == "high" for item in result.evidence)
    assert result.correlated_log_timestamps == [START + timedelta(minutes=5)]
    assert result.warnings == []


def test_collect_metrics_derives_data_delay_when_cluster_active_without_resource_pressure():
    client = cloudwatch_client()
    stubber = Stubber(client)
    _add_metric_responses(
        stubber,
        {
            "IsIdle": [0, 0],
            "AppsRunning": [1, 1],
            "AppsPending": [0, 0],
            "ContainerPending": [0, 0],
            "YARNMemoryAvailablePercentage": [65, 70],
            "HDFSUtilization": [20, 25],
            "MRUnhealthyNodes": [0, 0],
            "MRLostNodes": [0, 0],
            "TotalLoad": [3, 4],
        },
    )

    with stubber:
        result = CloudWatchMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            TimeWindow(start=START, end=END),
        )

    assert result.flags.running_job_resource_pressure_possible is False
    assert result.flags.running_job_data_delay_possible is True
    assert result.evidence[-1].signal == "Cluster is active without obvious CloudWatch resource pressure."


def test_missing_metric_data_adds_recoverable_warnings():
    client = cloudwatch_client()
    stubber = Stubber(client)
    _add_metric_responses(stubber, {spec.name: [] for spec in METRIC_SPECS})

    with stubber:
        result = CloudWatchMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            TimeWindow(start=START, end=END),
        )

    assert all(metric.missing for metric in result.metrics)
    assert {warning.code for warning in result.warnings} == {"MISSING_METRIC_DATA"}
    assert len(result.warnings) == len(METRIC_SPECS)
    assert result.evidence == []
    assert result.flags.running_job_resource_pressure_possible is False


def test_metric_permission_failure_is_recoverable_warning():
    client = cloudwatch_client()
    stubber = Stubber(client)
    first, *rest = METRIC_SPECS
    stubber.add_client_error(
        "get_metric_statistics",
        service_error_code="AccessDeniedException",
        service_message="User is not authorized",
        http_status_code=403,
        expected_params=_expected_params(first),
    )
    _add_metric_responses(stubber, {spec.name: [] for spec in rest}, specs=rest)

    with stubber:
        result = CloudWatchMetricsCollector(client=client).collect_metrics(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            TimeWindow(start=START, end=END),
        )

    assert result.metrics[0].metric_name == first.name
    assert result.metrics[0].missing is True
    assert result.warnings[0].code == "PERMISSION_DENIED"
    assert result.warnings[0].operation == f"GetMetricStatistics:{first.name}"


def test_invalid_time_window_returns_warning_without_cloudwatch_call():
    result = CloudWatchMetricsCollector(client=cloudwatch_client()).collect_metrics(
        ACCOUNT_ID,
        REGION,
        CLUSTER_ID,
        TimeWindow(start=END, end=START),
    )

    assert result.metrics == []
    assert result.warnings[0].code == "INVALID_TIME_WINDOW"
    assert result.flags.running_job_resource_pressure_possible is False


def _add_metric_responses(
    stubber: Stubber,
    values_by_metric: dict[str, list[float]],
    *,
    specs=METRIC_SPECS,
) -> None:
    for spec in specs:
        values = values_by_metric[spec.name]
        datapoints = [
            {
                "Timestamp": START + timedelta(minutes=5 * index),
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
        "Namespace": EMR_NAMESPACE,
        "MetricName": spec.name,
        "Dimensions": [{"Name": "JobFlowId", "Value": CLUSTER_ID}],
        "StartTime": START,
        "EndTime": END,
        "Period": EMR_METRIC_PERIOD_SECONDS,
        "Statistics": [spec.statistic],
    }


def _metric(metrics, name):
    return next(metric for metric in metrics if metric.metric_name == name)
