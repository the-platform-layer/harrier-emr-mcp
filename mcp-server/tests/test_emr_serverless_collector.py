from datetime import datetime, timezone

import boto3
from botocore.stub import Stubber

from harrier_mcp.analyzers.emr_serverless_collector import EmrServerlessCollector


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
APPLICATION_ID = "00f1app"
JOB_RUN_ID = "00f1job"
ARN = f"arn:aws:emr-serverless:{REGION}:{ACCOUNT_ID}:/applications/{APPLICATION_ID}"
JOB_ARN = f"{ARN}/jobruns/{JOB_RUN_ID}"
START = datetime(2026, 5, 30, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 30, 1, 10, tzinfo=timezone.utc)


def serverless_client():
    return boto3.client(
        "emr-serverless",
        region_name=REGION,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
    )


def test_get_application_extracts_monitoring_configuration():
    client = serverless_client()
    stubber = Stubber(client)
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
                        "logUri": "s3://harrier-serverless-logs/serverless/",
                    },
                    "cloudWatchLoggingConfiguration": {
                        "enabled": True,
                        "logGroupName": "/aws/emr-serverless",
                        "logStreamNamePrefix": "custom-prefix",
                        "logTypes": {"SPARK_DRIVER": ["STDERR"]},
                    },
                },
            }
        },
        {"applicationId": APPLICATION_ID},
    )

    with stubber:
        details = EmrServerlessCollector(client=client).get_application(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
        )

    assert details.application_id == APPLICATION_ID
    assert details.release_label == "emr-7.2.0"
    assert details.monitoring_configuration.s3.log_uri == "s3://harrier-serverless-logs/serverless/"
    assert details.monitoring_configuration.cloudwatch.enabled is True
    assert details.monitoring_configuration.cloudwatch.log_stream_name_prefix == "custom-prefix"
    assert details.warnings == []


def test_get_job_run_extracts_state_attempt_and_override_monitoring():
    client = serverless_client()
    stubber = Stubber(client)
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
                        "s3MonitoringConfiguration": {
                            "logUri": "s3://job-override-logs/serverless/",
                        },
                        "cloudWatchLoggingConfiguration": {
                            "enabled": True,
                            "logGroupName": "/aws/emr-serverless/jobs",
                            "logStreamNamePrefix": "job-prefix",
                        },
                    }
                },
                "retryPolicy": {"maxAttempts": 2, "maxFailedAttemptsPerHour": 1},
                "attempt": 2,
                "attemptCreatedAt": START,
                "attemptUpdatedAt": END,
                "startedAt": START,
                "endedAt": END,
                "queuedDurationMilliseconds": 3000,
            }
        },
        {"applicationId": APPLICATION_ID, "jobRunId": JOB_RUN_ID, "attempt": 2},
    )

    with stubber:
        details = EmrServerlessCollector(client=client).get_job_run(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
            JOB_RUN_ID,
            attempt=2,
        )

    assert details.job_run_id == JOB_RUN_ID
    assert details.normalized_job_state == "failed"
    assert details.execution_role.endswith("emr-serverless-job-role")
    assert details.attempt == 2
    assert details.monitoring_configuration.s3.log_uri == "s3://job-override-logs/serverless/"
    assert details.monitoring_configuration.cloudwatch.log_group_name == "/aws/emr-serverless/jobs"
    assert details.retry_policy["maxAttempts"] == 2


def test_list_job_run_attempts_returns_attempt_summaries():
    client = serverless_client()
    stubber = Stubber(client)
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

    with stubber:
        result = EmrServerlessCollector(client=client).list_job_run_attempts(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
            JOB_RUN_ID,
        )

    assert len(result.attempts) == 1
    assert result.attempts[0].attempt == 1
    assert result.attempts[0].state == "FAILED"
    assert result.warnings == []


def test_get_job_run_permission_failure_is_recoverable_warning():
    client = serverless_client()
    stubber = Stubber(client)
    stubber.add_client_error(
        "get_job_run",
        service_error_code="AccessDeniedException",
        service_message="User is not authorized",
        http_status_code=403,
        expected_params={"applicationId": APPLICATION_ID, "jobRunId": JOB_RUN_ID},
    )

    with stubber:
        details = EmrServerlessCollector(client=client).get_job_run(
            ACCOUNT_ID,
            REGION,
            APPLICATION_ID,
            JOB_RUN_ID,
        )

    assert details.found is False
    assert details.warnings[0].code == "PERMISSION_DENIED"
    assert details.warnings[0].operation == "GetJobRun"
