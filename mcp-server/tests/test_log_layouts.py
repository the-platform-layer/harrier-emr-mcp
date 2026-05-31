from datetime import datetime, timezone

from harrier_mcp.runtimes.log_layouts import (
    EmrEc2LogLayout,
    EmrEksLogLayout,
    EmrServerlessLogLayout,
)


BUCKET = "harrier-demo-logs"
STAMP = datetime(2026, 5, 30, tzinfo=timezone.utc)


def obj(key: str) -> dict:
    return {"Key": key, "Size": 123, "LastModified": STAMP}


def test_ec2_layout_discovers_step_and_executor_sources():
    layout = EmrEc2LogLayout()
    result = layout.discover_s3_sources(
        bucket=BUCKET,
        objects=[
            obj("emr/j-123/steps/s-123/stderr.gz"),
            obj("emr/j-123/steps/s-123/controller.gz"),
            obj("emr/j-123/containers/application_1/container_01/stdout.gz"),
            obj("emr/j-999/steps/s-123/stderr.gz"),
        ],
        cluster_id="j-123",
        prefix="emr",
        step_id="s-123",
        yarn_application_id="application_1",
    )

    assert [source.role for source in result.sources] == ["step", "controller", "executor"]
    assert result.sources[0].runtime == "emr_ec2"
    assert result.sources[0].backend == "s3"
    assert result.sources[0].gzip is True
    assert result.sources[0].metadata["cluster_id"] == "j-123"


def test_serverless_layout_discovers_attempt_specific_driver_and_executor_sources():
    layout = EmrServerlessLogLayout()
    result = layout.discover_s3_sources(
        bucket=BUCKET,
        prefix="serverless",
        serverless_application_id="00f1app",
        job_run_id="00f1job",
        attempt=2,
        objects=[
            obj("serverless/applications/00f1app/jobs/00f1job/attempts/2/SPARK_DRIVER/stderr.gz"),
            obj("serverless/applications/00f1app/jobs/00f1job/attempts/2/SPARK_EXECUTOR/1/stdout.gz"),
            obj("serverless/applications/00f1app/jobs/00f1job/SPARK_DRIVER/old-attempt.gz"),
        ],
    )

    assert layout.s3_job_prefix(
        prefix="serverless",
        serverless_application_id="00f1app",
        job_run_id="00f1job",
        attempt=2,
    ) == "serverless/applications/00f1app/jobs/00f1job/attempts/2/"
    assert layout.s3_job_prefixes(
        prefix="serverless",
        serverless_application_id="00f1app",
        job_run_id="00f1job",
        attempt=2,
    ) == [
        "serverless/applications/00f1app/jobs/00f1job/attempts/2/",
        "serverless/applications/00f1app/jobs/00f1job/",
    ]
    assert [source.role for source in result.sources] == ["driver", "executor"]
    assert result.sources[0].metadata["serverless_application_id"] == "00f1app"
    assert result.sources[1].source_uri.endswith("/SPARK_EXECUTOR/1/stdout.gz")


def test_serverless_layout_discovers_cloudwatch_streams():
    layout = EmrServerlessLogLayout()
    result = layout.discover_cloudwatch_sources(
        log_group="/aws/emr-serverless",
        serverless_application_id="00f1app",
        job_run_id="00f1job",
        log_streams=[
            "applications/00f1app/jobs/00f1job/SPARK_DRIVER/stderr",
            "applications/00f1app/jobs/00f1job/SPARK_EXECUTOR/1/stdout",
            "applications/other/jobs/00f1job/SPARK_DRIVER/stderr",
        ],
    )

    assert [source.role for source in result.sources] == ["driver", "executor"]
    assert result.sources[0].backend == "cloudwatch"
    assert result.sources[0].log_group == "/aws/emr-serverless"


def test_serverless_layout_discovers_current_cloudwatch_streams_when_attempt_is_known():
    layout = EmrServerlessLogLayout()
    result = layout.discover_cloudwatch_sources(
        log_group="/aws/emr-serverless",
        serverless_application_id="00f1app",
        job_run_id="00f1job",
        attempt=1,
        log_stream_prefix="harrier-demo/executor_oom/run-123",
        log_streams=[
            (
                "harrier-demo/executor_oom/run-123/applications/00f1app/jobs/00f1job/"
                "SPARK_DRIVER/stderr"
            ),
            (
                "harrier-demo/executor_oom/run-123/applications/00f1app/jobs/00f1job/"
                "SPARK_EXECUTOR/1/stdout"
            ),
            (
                "harrier-demo/executor_oom/run-123/applications/00f1app/jobs/00f1job/"
                "attempts/1/SPARK_DRIVER/stdout"
            ),
        ],
    )

    assert [source.role for source in result.sources] == ["driver", "executor", "driver"]


def test_eks_layout_discovers_submitter_driver_and_executor_sources():
    layout = EmrEksLogLayout()
    result = layout.discover_s3_sources(
        bucket=BUCKET,
        prefix="eks",
        virtual_cluster_id="vc-123",
        job_run_id="job-123",
        objects=[
            obj("eks/vc-123/jobs/job-123/containers/spark-submit/stderr.gz"),
            obj("eks/vc-123/jobs/job-123/containers/spark-driver/stdout.gz"),
            obj("eks/vc-123/jobs/job-123/containers/spark-executor-1/stdout.gz"),
            obj("eks/vc-123/jobs/job-999/containers/spark-driver/stdout.gz"),
        ],
    )

    assert layout.s3_job_prefix(
        prefix="eks",
        virtual_cluster_id="vc-123",
        job_run_id="job-123",
    ) == "eks/vc-123/jobs/job-123/containers/"
    assert [source.role for source in result.sources] == ["submitter", "driver", "executor"]
    assert result.sources[0].runtime == "emr_eks"
    assert result.sources[0].metadata["virtual_cluster_id"] == "vc-123"


def test_eks_layout_discovers_cloudwatch_streams_under_prefix():
    layout = EmrEksLogLayout()
    result = layout.discover_cloudwatch_sources(
        log_group="/aws/emr-on-eks/jobs",
        log_stream_prefix="vc-123/jobs/job-123/containers",
        log_streams=[
            "vc-123/jobs/job-123/containers/spark-submit/stderr",
            "vc-123/jobs/job-123/containers/spark-driver/stdout",
            "vc-123/jobs/job-123/containers/spark-executor-1/stdout",
            "vc-123/jobs/job-999/containers/spark-driver/stdout",
        ],
    )

    assert [source.role for source in result.sources] == ["submitter", "driver", "executor"]
    assert result.sources[1].source_uri.endswith("/vc-123/jobs/job-123/containers/spark-driver/stdout")
