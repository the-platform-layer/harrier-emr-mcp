import gzip
from datetime import datetime, timezone
from io import BytesIO

import boto3
from botocore.response import StreamingBody
from botocore.stub import Stubber

from harrier_mcp.analyzers.log_sources import LogSource
from harrier_mcp.analyzers.s3_log_source_collector import S3LogSourceCollector


REGION = "ap-southeast-2"
BUCKET = "harrier-serverless-logs"
KEY = "serverless/applications/app/jobs/job/SPARK_DRIVER/stderr.gz"
PREFIX = "serverless/applications/app/jobs/job/"
STAMP = datetime(2026, 5, 30, tzinfo=timezone.utc)


def s3_client():
    return boto3.client(
        "s3",
        region_name=REGION,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
    )


def stream(payload: bytes) -> StreamingBody:
    return StreamingBody(BytesIO(payload), len(payload))


def test_s3_log_source_collector_lists_and_scans_bounded_logs():
    client = s3_client()
    stubber = Stubber(client)
    stubber.add_response(
        "list_objects_v2",
        {
            "IsTruncated": False,
            "Name": BUCKET,
            "Prefix": PREFIX,
            "KeyCount": 1,
            "MaxKeys": 100,
            "Contents": [{"Key": KEY, "Size": 100, "LastModified": STAMP}],
        },
        {"Bucket": BUCKET, "Prefix": PREFIX, "MaxKeys": 100},
    )
    stubber.add_response(
        "get_object",
        {"Body": stream(gzip.compress(b"AccessDenied reading s3://demo/raw/events.csv"))},
        {"Bucket": BUCKET, "Key": KEY, "Range": "bytes=0-65535"},
    )

    source = LogSource(
        runtime="emr_serverless",
        backend="s3",
        role="driver",
        source_uri=f"s3://{BUCKET}/{KEY}",
        bucket=BUCKET,
        key=KEY,
        gzip=True,
    )

    with stubber:
        collector = S3LogSourceCollector(client=client)
        discovery = collector.list_objects(bucket=BUCKET, prefix=PREFIX)
        result = collector.collect_logs(log_sources=[source])

    assert discovery.objects[0]["Key"] == KEY
    assert result.evidence[0].source == "driver_logs"
    assert result.evidence[0].signal == "Log contains an S3 or AWS access denied signal."
    assert result.warnings == []


def test_s3_log_source_collector_rejects_non_s3_source():
    result = S3LogSourceCollector(client=s3_client()).collect_logs(
        log_sources=[
            LogSource(
                runtime="emr_serverless",
                backend="cloudwatch",
                role="driver",
                source_uri="cloudwatch://group/stream",
                log_group="group",
                log_stream="stream",
            )
        ]
    )

    assert result.evidence == []
    assert result.warnings[0].code == "INVALID_LOG_SOURCE"
