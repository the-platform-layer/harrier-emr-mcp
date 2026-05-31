from datetime import datetime, timezone

import boto3
from botocore.stub import Stubber

from harrier_mcp.analyzers.emr_eks_collector import EmrEksCollector


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
VIRTUAL_CLUSTER_ID = "vc-1234567890abcdef0"
JOB_RUN_ID = "job-run-123"
ARN = f"arn:aws:emr-containers:{REGION}:{ACCOUNT_ID}:/virtualclusters/{VIRTUAL_CLUSTER_ID}"
JOB_ARN = f"{ARN}/jobruns/{JOB_RUN_ID}"
START = datetime(2026, 5, 31, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 31, 1, 10, tzinfo=timezone.utc)


def eks_client():
    return boto3.client(
        "emr-containers",
        region_name=REGION,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
    )


class FakeEksClient:
    def __init__(self, response: dict):
        self.response = response

    def describe_job_run(self, **kwargs):
        assert kwargs == {"id": JOB_RUN_ID, "virtualClusterId": VIRTUAL_CLUSTER_ID}
        return self.response


def test_describe_virtual_cluster_extracts_eks_namespace():
    client = eks_client()
    stubber = Stubber(client)
    stubber.add_response(
        "describe_virtual_cluster",
        {
            "virtualCluster": {
                "id": VIRTUAL_CLUSTER_ID,
                "name": "analytics-dev",
                "arn": ARN,
                "state": "RUNNING",
                "containerProvider": {
                    "type": "EKS",
                    "id": "eks-analytics-dev",
                    "info": {"eksInfo": {"namespace": "emr-jobs"}},
                },
                "createdAt": START,
            }
        },
        {"id": VIRTUAL_CLUSTER_ID},
    )

    with stubber:
        details = EmrEksCollector(client=client).describe_virtual_cluster(
            ACCOUNT_ID,
            REGION,
            VIRTUAL_CLUSTER_ID,
        )

    assert details.virtual_cluster_id == VIRTUAL_CLUSTER_ID
    assert details.eks_cluster_id == "eks-analytics-dev"
    assert details.namespace == "emr-jobs"
    assert details.warnings == []


def test_describe_job_run_extracts_metadata_monitoring_and_retry_status():
    client = eks_client()
    stubber = Stubber(client)
    stubber.add_response(
        "describe_job_run",
        {
            "jobRun": {
                "id": JOB_RUN_ID,
                "name": "failed-spark",
                "virtualClusterId": VIRTUAL_CLUSTER_ID,
                "arn": JOB_ARN,
                "state": "FAILED",
                "clientToken": "client-token",
                "executionRoleArn": "arn:aws:iam::111122223333:role/emr-eks-job-role",
                "releaseLabel": "emr-7.2.0-latest",
                "configurationOverrides": {
                    "monitoringConfiguration": {
                        "persistentAppUI": "ENABLED",
                        "s3MonitoringConfiguration": {"logUri": "s3://harrier-eks-logs/eks/"},
                        "cloudWatchMonitoringConfiguration": {
                            "logGroupName": "/aws/emr-on-eks/jobs",
                            "logStreamNamePrefix": "cw-prefix",
                        },
                    }
                },
                "jobDriver": {
                    "sparkSubmitJobDriver": {
                        "entryPoint": "s3://jobs/job.py",
                        "sparkSubmitParameters": "--conf spark.executor.instances=2",
                    }
                },
                "createdAt": START,
                "createdBy": "arn:aws:iam::111122223333:user/demo",
                "finishedAt": END,
                "stateDetails": "Driver failed",
                "failureReason": "USER_ERROR",
            }
        },
        {"id": JOB_RUN_ID, "virtualClusterId": VIRTUAL_CLUSTER_ID},
    )

    with stubber:
        details = EmrEksCollector(client=client).describe_job_run(
            ACCOUNT_ID,
            REGION,
            VIRTUAL_CLUSTER_ID,
            JOB_RUN_ID,
        )

    assert details.job_run_id == JOB_RUN_ID
    assert details.normalized_job_state == "failed"
    assert details.execution_role_arn.endswith("emr-eks-job-role")
    assert details.release_label == "emr-7.2.0-latest"
    assert details.monitoring_configuration.s3.log_uri == "s3://harrier-eks-logs/eks/"
    assert details.monitoring_configuration.cloudwatch.log_group_name == "/aws/emr-on-eks/jobs"
    assert details.retry_policy_configuration == {}
    assert details.retry_policy_execution == {}


def test_describe_job_run_accepts_newer_retry_and_rotation_fields_from_client():
    client = FakeEksClient(
        {
            "jobRun": {
                "id": JOB_RUN_ID,
                "virtualClusterId": VIRTUAL_CLUSTER_ID,
                "state": "FAILED",
                "configurationOverrides": {
                    "monitoringConfiguration": {
                        "containerLogRotationConfiguration": {
                            "rotationSize": "2GB",
                            "maxFilesToKeep": 5,
                        }
                    }
                },
                "retryPolicyConfiguration": {"maxAttempts": 2},
                "retryPolicyExecution": {"currentAttemptCount": 2},
            }
        }
    )

    details = EmrEksCollector(client=client).describe_job_run(
        ACCOUNT_ID,
        REGION,
        VIRTUAL_CLUSTER_ID,
        JOB_RUN_ID,
    )

    assert details.retry_policy_configuration["maxAttempts"] == 2
    assert details.retry_policy_execution["currentAttemptCount"] == 2
    assert details.monitoring_configuration.container_log_rotation["rotationSize"] == "2GB"


def test_list_job_runs_returns_job_summaries():
    client = eks_client()
    stubber = Stubber(client)
    stubber.add_response(
        "list_job_runs",
        {
            "jobRuns": [
                {
                    "id": JOB_RUN_ID,
                    "name": "failed-spark",
                    "virtualClusterId": VIRTUAL_CLUSTER_ID,
                    "arn": JOB_ARN,
                    "state": "FAILED",
                    "releaseLabel": "emr-7.2.0-latest",
                    "createdAt": START,
                    "finishedAt": END,
                }
            ]
        },
        {"virtualClusterId": VIRTUAL_CLUSTER_ID, "maxResults": 10},
    )

    with stubber:
        result = EmrEksCollector(client=client).list_job_runs(
            ACCOUNT_ID,
            REGION,
            VIRTUAL_CLUSTER_ID,
        )

    assert len(result.job_runs) == 1
    assert result.job_runs[0].job_run_id == JOB_RUN_ID
    assert result.job_runs[0].normalized_job_state == "failed"
    assert result.warnings == []


def test_describe_job_run_permission_failure_is_recoverable_warning():
    client = eks_client()
    stubber = Stubber(client)
    stubber.add_client_error(
        "describe_job_run",
        service_error_code="AccessDeniedException",
        service_message="User is not authorized",
        http_status_code=403,
        expected_params={"id": JOB_RUN_ID, "virtualClusterId": VIRTUAL_CLUSTER_ID},
    )

    with stubber:
        details = EmrEksCollector(client=client).describe_job_run(
            ACCOUNT_ID,
            REGION,
            VIRTUAL_CLUSTER_ID,
            JOB_RUN_ID,
        )

    assert details.found is False
    assert details.warnings[0].code == "PERMISSION_DENIED"
    assert details.warnings[0].operation == "DescribeJobRun"
