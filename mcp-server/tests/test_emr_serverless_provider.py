import gzip
from datetime import datetime, timezone
from io import BytesIO

import boto3
from botocore.response import StreamingBody
from botocore.stub import Stubber

from harrier_mcp.analyzers.cloudwatch_log_collector import CloudWatchLogCollector
from harrier_mcp.analyzers.emr_serverless_collector import EmrServerlessCollector
from harrier_mcp.analyzers.emr_serverless_metrics import EmrServerlessMetricCollectionResult
from harrier_mcp.analyzers.s3_log_source_collector import S3LogSourceCollector
from harrier_mcp.storage.local import MemoryInvestigationStore
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
APPLICATION_ID = "00f1app"
JOB_RUN_ID = "00f1job"
ARN = f"arn:aws:emr-serverless:{REGION}:{ACCOUNT_ID}:/applications/{APPLICATION_ID}"
JOB_ARN = f"{ARN}/jobruns/{JOB_RUN_ID}"
START = datetime(2026, 5, 30, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 30, 1, 10, tzinfo=timezone.utc)
S3_BUCKET = "harrier-serverless-logs"
S3_PREFIX = f"serverless/applications/{APPLICATION_ID}/jobs/{JOB_RUN_ID}/attempts/1/"
DRIVER_KEY = f"{S3_PREFIX}SPARK_DRIVER/stderr.gz"
EXECUTOR_KEY = f"{S3_PREFIX}SPARK_EXECUTOR/1/stdout.gz"
LOG_GROUP = "/aws/emr-serverless"
LOG_STREAM_PREFIX = "cw-prefix"
LOG_STREAM = f"{LOG_STREAM_PREFIX}/applications/{APPLICATION_ID}/jobs/{JOB_RUN_ID}/attempts/1/SPARK_DRIVER/stderr"


def client(service: str):
    return boto3.client(
        service,
        region_name=REGION,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
    )


def stream(payload: bytes) -> StreamingBody:
    return StreamingBody(BytesIO(payload), len(payload))


def millis(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def test_serverless_provider_classifies_synthetic_s3_and_cloudwatch_logs():
    serverless_client = client("emr-serverless")
    s3_client = client("s3")
    logs_client = client("logs")
    serverless_stubber = Stubber(serverless_client)
    s3_stubber = Stubber(s3_client)
    logs_stubber = Stubber(logs_client)

    _stub_application(serverless_stubber)
    _stub_job_run(serverless_stubber)
    _stub_attempts(serverless_stubber)
    _stub_s3_logs(s3_stubber)
    _stub_cloudwatch_logs(logs_stubber)

    store = MemoryInvestigationStore()
    metric_collector = FakeServerlessMetricCollector()
    with serverless_stubber, s3_stubber, logs_stubber:
        response = start_emr_investigation(
            {
                "account_id": ACCOUNT_ID,
                "region": REGION,
                "runtime": "emr_serverless",
                "target": {
                    "serverless_application_id": APPLICATION_ID,
                    "job_run_id": JOB_RUN_ID,
                },
                "time_window": {"start": START, "end": END},
            },
            services=InvestigationServices(
                serverless_collector=EmrServerlessCollector(client=serverless_client),
                s3_log_source_collector=S3LogSourceCollector(client=s3_client),
                cloudwatch_log_collector=CloudWatchLogCollector(client=logs_client),
                serverless_metric_collector=metric_collector,
                store=store,
                investigation_id_factory=lambda: "inv-serverless-001",
            ),
        )

    assert response.root_cause.category == "S3_ACCESS_DENIED"
    assert response.request["runtime"] == "emr_serverless"
    assert any(item.source == "driver_logs" for item in response.evidence_summary)
    assert metric_collector.called_with["log_timestamps"] == [START, END, START]
    assert not any("Slice 25" in warning for warning in response.warnings)

    report = get_investigation_report({"investigation_id": "inv-serverless-001"}, store=store)
    assert report.findings[0]["category"] == "S3_ACCESS_DENIED"
    assert {item.source for item in report.evidence} == {"driver_logs", "executor_logs"}
    assert [event["event"] for event in report.timeline] == [
        "serverless_application_created",
        "serverless_application_updated",
        "serverless_job_created",
        "serverless_attempt_created",
        "serverless_job_started",
        "serverless_job_ended",
    ]


class FakeServerlessMetricCollector:
    def __init__(self) -> None:
        self.called_with = {}

    def collect_metrics(
        self,
        account_id,
        region,
        application_id,
        job_run_id,
        time_window,
        *,
        application_name=None,
        job_name=None,
        log_timestamps=None,
    ) -> EmrServerlessMetricCollectionResult:
        self.called_with = {
            "account_id": account_id,
            "region": region,
            "application_id": application_id,
            "job_run_id": job_run_id,
            "time_window": time_window,
            "application_name": application_name,
            "job_name": job_name,
            "log_timestamps": log_timestamps,
        }
        return EmrServerlessMetricCollectionResult(
            account_id=account_id,
            region=region,
            application_id=application_id,
            job_run_id=job_run_id,
            application_name=application_name or "[Unspecified]",
            job_name=job_name or "[Unspecified]",
            start=time_window.start,
            end=time_window.end,
        )


def _stub_application(stubber: Stubber) -> None:
    stubber.add_response(
        "get_application",
        {
            "application": {
                "applicationId": APPLICATION_ID,
                "name": "harrier-serverless",
                "arn": ARN,
                "releaseLabel": "emr-7.2.0",
                "type": "SPARK",
                "state": "STARTED",
                "stateDetails": "Ready",
                "createdAt": START,
                "updatedAt": START,
                "monitoringConfiguration": {
                    "s3MonitoringConfiguration": {
                        "logUri": f"s3://{S3_BUCKET}/serverless/",
                    }
                },
            }
        },
        {"applicationId": APPLICATION_ID},
    )


def _stub_job_run(stubber: Stubber) -> None:
    stubber.add_response(
        "get_job_run",
        {
            "jobRun": {
                "applicationId": APPLICATION_ID,
                "jobRunId": JOB_RUN_ID,
                "name": "failed-job",
                "arn": JOB_ARN,
                "createdBy": "arn:aws:iam::111122223333:user/demo",
                "createdAt": START,
                "updatedAt": END,
                "executionRole": "arn:aws:iam::111122223333:role/emr-serverless-job-role",
                "state": "FAILED",
                "stateDetails": "Driver failed",
                "releaseLabel": "emr-7.2.0",
                "jobDriver": {"sparkSubmit": {"entryPoint": "s3://jobs/job.py"}},
                "configurationOverrides": {
                    "monitoringConfiguration": {
                        "cloudWatchLoggingConfiguration": {
                            "enabled": True,
                            "logGroupName": LOG_GROUP,
                            "logStreamNamePrefix": LOG_STREAM_PREFIX,
                        }
                    }
                },
                "attempt": 1,
                "attemptCreatedAt": START,
                "attemptUpdatedAt": END,
                "startedAt": START,
                "endedAt": END,
            }
        },
        {"applicationId": APPLICATION_ID, "jobRunId": JOB_RUN_ID},
    )


def _stub_attempts(stubber: Stubber) -> None:
    stubber.add_response(
        "list_job_run_attempts",
        {
            "jobRunAttempts": [
                {
                    "applicationId": APPLICATION_ID,
                    "id": JOB_RUN_ID,
                    "arn": JOB_ARN,
                    "createdBy": "arn:aws:iam::111122223333:user/demo",
                    "jobCreatedAt": START,
                    "createdAt": START,
                    "updatedAt": END,
                    "executionRole": "arn:aws:iam::111122223333:role/emr-serverless-job-role",
                    "state": "FAILED",
                    "stateDetails": "Attempt failed",
                    "releaseLabel": "emr-7.2.0",
                    "attempt": 1,
                }
            ]
        },
        {"applicationId": APPLICATION_ID, "jobRunId": JOB_RUN_ID, "maxResults": 25},
    )


def _stub_s3_logs(stubber: Stubber) -> None:
    stubber.add_response(
        "list_objects_v2",
        {
            "IsTruncated": False,
            "Name": S3_BUCKET,
            "Prefix": S3_PREFIX,
            "KeyCount": 2,
            "MaxKeys": 100,
            "Contents": [
                {"Key": DRIVER_KEY, "Size": 100, "LastModified": START},
                {"Key": EXECUTOR_KEY, "Size": 100, "LastModified": END},
            ],
        },
        {"Bucket": S3_BUCKET, "Prefix": S3_PREFIX, "MaxKeys": 100},
    )
    stubber.add_response(
        "get_object",
        {"Body": stream(gzip.compress(b"AccessDenied reading s3://demo/raw/events.csv"))},
        {"Bucket": S3_BUCKET, "Key": DRIVER_KEY, "Range": "bytes=0-65535"},
    )
    stubber.add_response(
        "get_object",
        {"Body": stream(gzip.compress(b"executor lost because container exited"))},
        {"Bucket": S3_BUCKET, "Key": EXECUTOR_KEY, "Range": "bytes=0-65535"},
    )


def _stub_cloudwatch_logs(stubber: Stubber) -> None:
    stubber.add_response(
        "describe_log_streams",
        {"logStreams": [{"logStreamName": LOG_STREAM}]},
        {"logGroupName": LOG_GROUP, "limit": 50, "logStreamNamePrefix": LOG_STREAM_PREFIX},
    )
    stubber.add_response(
        "get_log_events",
        {
            "events": [
                {
                    "timestamp": millis(START),
                    "message": "ModuleNotFoundError: No module named demo_lib",
                }
            ],
            "nextForwardToken": "fwd",
            "nextBackwardToken": "back",
        },
        {
            "logGroupName": LOG_GROUP,
            "logStreamName": LOG_STREAM,
            "startFromHead": True,
            "limit": 200,
            "startTime": millis(START),
            "endTime": millis(END),
        },
    )
