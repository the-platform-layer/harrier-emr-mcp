import gzip
from datetime import datetime, timezone
from io import BytesIO

import boto3
from botocore.response import StreamingBody
from botocore.stub import Stubber

from harrier_mcp.analyzers.cloudwatch_log_collector import CloudWatchLogCollector
from harrier_mcp.analyzers.emr_eks_collector import (
    EksJobRunDetails,
    EksJobRunsResult,
    EksVirtualClusterDetails,
    EmrEksCollector,
)
from harrier_mcp.analyzers.kubernetes_diagnostics import KubernetesDiagnosticsResult
from harrier_mcp.analyzers.s3_log_source_collector import S3LogSourceCollector
from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.storage.local import MemoryInvestigationStore
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
VIRTUAL_CLUSTER_ID = "vc-1234567890abcdef0"
JOB_RUN_ID = "job-run-123"
ARN = f"arn:aws:emr-containers:{REGION}:{ACCOUNT_ID}:/virtualclusters/{VIRTUAL_CLUSTER_ID}"
JOB_ARN = f"{ARN}/jobruns/{JOB_RUN_ID}"
START = datetime(2026, 5, 31, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 31, 1, 10, tzinfo=timezone.utc)
S3_BUCKET = "harrier-eks-logs"
S3_PREFIX = f"eks/{VIRTUAL_CLUSTER_ID}/jobs/{JOB_RUN_ID}/containers/"
SUBMITTER_KEY = f"{S3_PREFIX}spark-submit/stdout.gz"
DRIVER_KEY = f"{S3_PREFIX}spark-application-1/spark-{JOB_RUN_ID}-driver/stderr.gz"
EXECUTOR_KEY = f"{S3_PREFIX}spark-application-1/spark-{JOB_RUN_ID}-exec-1/stdout.gz"
LOG_GROUP = "/aws/emr-on-eks/jobs"
LOG_STREAM_PREFIX = "cw-prefix"
CW_JOB_PREFIX = f"{LOG_STREAM_PREFIX}/{VIRTUAL_CLUSTER_ID}/jobs/{JOB_RUN_ID}/containers"
LOG_STREAM = f"{CW_JOB_PREFIX}/spark-application-1/spark-{JOB_RUN_ID}-driver/stderr"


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


def test_eks_provider_classifies_synthetic_driver_and_executor_logs():
    eks_client = client("emr-containers")
    s3_client = client("s3")
    logs_client = client("logs")
    eks_stubber = Stubber(eks_client)
    s3_stubber = Stubber(s3_client)
    logs_stubber = Stubber(logs_client)

    _stub_virtual_cluster(eks_stubber)
    _stub_job_run(eks_stubber)
    _stub_job_runs(eks_stubber)
    _stub_s3_logs(s3_stubber)
    _stub_cloudwatch_logs(logs_stubber)

    store = MemoryInvestigationStore()
    with eks_stubber, s3_stubber, logs_stubber:
        response = start_emr_investigation(
            {
                "account_id": ACCOUNT_ID,
                "region": REGION,
                "runtime": "emr_eks",
                "target": {
                    "virtual_cluster_id": VIRTUAL_CLUSTER_ID,
                    "job_run_id": JOB_RUN_ID,
                    "eks_cluster_name": "eks-analytics-dev",
                    "namespace": "emr-jobs",
                },
                "time_window": {"start": START, "end": END},
            },
            services=InvestigationServices(
                eks_collector=EmrEksCollector(client=eks_client),
                s3_log_source_collector=S3LogSourceCollector(client=s3_client),
                cloudwatch_log_collector=CloudWatchLogCollector(client=logs_client),
                store=store,
                investigation_id_factory=lambda: "inv-eks-001",
            ),
        )

    assert response.root_cause.category == "EXECUTOR_OOM"
    assert response.request["runtime"] == "emr_eks"
    assert response.request["target"]["virtual_cluster_id"] == VIRTUAL_CLUSTER_ID
    assert any(item.source == "executor_logs" for item in response.evidence_summary)
    assert any("metric collection is not implemented" in warning for warning in response.warnings)

    report = get_investigation_report({"investigation_id": "inv-eks-001"}, store=store)
    assert report.findings[0]["category"] == "EXECUTOR_OOM"
    assert {item.source for item in report.evidence} >= {
        "controller_logs",
        "driver_logs",
        "executor_logs",
    }
    assert [event["event"] for event in report.timeline] == [
        "eks_virtual_cluster_created",
        "eks_job_created",
        "eks_job_finished",
    ]


def test_eks_provider_uses_optional_kubernetes_pod_evidence():
    store = MemoryInvestigationStore()

    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "runtime": "emr_eks",
            "target": {
                "virtual_cluster_id": VIRTUAL_CLUSTER_ID,
                "job_run_id": JOB_RUN_ID,
            },
        },
        services=InvestigationServices(
            eks_collector=FakeEksCollector(),
            kubernetes_collector=FakeKubernetesCollector(),
            store=store,
            investigation_id_factory=lambda: "inv-eks-k8s",
        ),
    )

    assert response.root_cause.category == "EKS_IMAGE_PULL_FAILURE"
    assert any(item.source == "kubernetes" for item in response.evidence_summary)

    report = get_investigation_report({"investigation_id": "inv-eks-k8s"}, store=store)
    assert report.findings[0]["category"] == "EKS_IMAGE_PULL_FAILURE"
    assert report.evidence[0].source_uri == "kubernetes://analytics-dev/emr-jobs/pods/driver"


class FakeEksCollector:
    def describe_virtual_cluster(self, account_id, region, virtual_cluster_id):
        return EksVirtualClusterDetails(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
            eks_cluster_id="analytics-dev",
            namespace="emr-jobs",
            created_at=START,
        )

    def describe_job_run(self, account_id, region, virtual_cluster_id, job_run_id):
        return EksJobRunDetails(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
            job_run_id=job_run_id,
            state="FAILED",
            normalized_job_state="failed",
            created_at=START,
            finished_at=END,
        )

    def list_job_runs(self, account_id, region, virtual_cluster_id):
        return EksJobRunsResult(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
        )


class FakeKubernetesCollector:
    def inspect_pods(self, *, cluster_name, namespace, virtual_cluster_id, job_run_id):
        assert cluster_name == "analytics-dev"
        assert namespace == "emr-jobs"
        assert virtual_cluster_id == VIRTUAL_CLUSTER_ID
        assert job_run_id == JOB_RUN_ID
        return KubernetesDiagnosticsResult(
            evidence=[
                EvidenceItem(
                    id="ev-k8s-001",
                    source="kubernetes",
                    source_uri="kubernetes://analytics-dev/emr-jobs/pods/driver",
                    severity="high",
                    signal="EKS image pull failure: pod driver waiting reason ImagePullBackOff.",
                    excerpt="pod=driver phase=Pending container=driver reason=ImagePullBackOff",
                )
            ]
        )


def _stub_virtual_cluster(stubber: Stubber) -> None:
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


def _stub_job_run(stubber: Stubber) -> None:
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
                        "s3MonitoringConfiguration": {"logUri": f"s3://{S3_BUCKET}/eks/"},
                        "cloudWatchMonitoringConfiguration": {
                            "logGroupName": LOG_GROUP,
                            "logStreamNamePrefix": LOG_STREAM_PREFIX,
                        },
                    }
                },
                "jobDriver": {"sparkSubmitJobDriver": {"entryPoint": "s3://jobs/job.py"}},
                "createdAt": START,
                "createdBy": "arn:aws:iam::111122223333:user/demo",
                "finishedAt": END,
                "stateDetails": "Executor failed",
                "failureReason": "USER_ERROR",
            }
        },
        {"id": JOB_RUN_ID, "virtualClusterId": VIRTUAL_CLUSTER_ID},
    )


def _stub_job_runs(stubber: Stubber) -> None:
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


def _stub_s3_logs(stubber: Stubber) -> None:
    stubber.add_response(
        "list_objects_v2",
        {
            "IsTruncated": False,
            "Name": S3_BUCKET,
            "Prefix": S3_PREFIX,
            "KeyCount": 3,
            "MaxKeys": 100,
            "Contents": [
                {"Key": SUBMITTER_KEY, "Size": 100, "LastModified": START},
                {"Key": DRIVER_KEY, "Size": 100, "LastModified": START},
                {"Key": EXECUTOR_KEY, "Size": 100, "LastModified": END},
            ],
        },
        {"Bucket": S3_BUCKET, "Prefix": S3_PREFIX, "MaxKeys": 100},
    )
    stubber.add_response(
        "get_object",
        {"Body": stream(gzip.compress(b"spark-submit failed: AccessDenied reading job assets"))},
        {"Bucket": S3_BUCKET, "Key": SUBMITTER_KEY, "Range": "bytes=0-65535"},
    )
    stubber.add_response(
        "get_object",
        {"Body": stream(gzip.compress(b"Driver observed executor failure"))},
        {"Bucket": S3_BUCKET, "Key": DRIVER_KEY, "Range": "bytes=0-65535"},
    )
    stubber.add_response(
        "get_object",
        {"Body": stream(gzip.compress(b"executor 1 java.lang.OutOfMemoryError: Java heap space"))},
        {"Bucket": S3_BUCKET, "Key": EXECUTOR_KEY, "Range": "bytes=0-65535"},
    )


def _stub_cloudwatch_logs(stubber: Stubber) -> None:
    stubber.add_response(
        "describe_log_streams",
        {"logStreams": [{"logStreamName": LOG_STREAM}]},
        {"logGroupName": LOG_GROUP, "limit": 50, "logStreamNamePrefix": CW_JOB_PREFIX},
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
