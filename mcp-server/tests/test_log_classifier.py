import pytest

from harrier_mcp.analyzers.log_classifier import classify_evidence
from harrier_mcp.analyzers.log_scanner import scan_log_text
from harrier_mcp.models.evidence import EvidenceItem


def ev(
    text: str,
    *,
    source: str = "executor_logs",
    source_uri: str = "s3://logs/example",
    severity: str = "medium",
    evidence_id: str = "ev-001",
) -> EvidenceItem:
    return EvidenceItem(
        id=evidence_id,
        source=source,
        source_uri=source_uri,
        severity=severity,
        signal=text,
        excerpt=text,
        redacted=True,
    )


@pytest.mark.parametrize(
    ("expected_category", "text", "source"),
    [
        ("KMS_ACCESS_DENIED", "AccessDeniedException calling kms:Decrypt for encrypted S3 data", "executor_logs"),
        ("S3_ACCESS_DENIED", "AccessDenied while reading s3://demo-bucket/raw/events.csv", "executor_logs"),
        ("S3_PATH_MISSING", "s3://demo-bucket/raw/missing.csv not found", "executor_logs"),
        ("DRIVER_OOM", "driver java.lang.OutOfMemoryError: Java heap space", "driver_logs"),
        ("EXECUTOR_OOM", "executor 3 java.lang.OutOfMemoryError: Java heap space", "executor_logs"),
        ("MEMORY_OVERHEAD", "YARN vmem exceeded memory limits during container allocation", "metrics"),
        ("EXECUTOR_LOST", "Executor lost because remote RPC client disassociated", "executor_logs"),
        ("DATA_SKEW", "Spark stage has skew ratio 14x and a hot partition", "spark"),
        ("SHUFFLE_SPILL", "Task reported memory bytes spilled and disk bytes spilled", "spark"),
        ("DEPENDENCY_VERSION_CONFLICT", "java.lang.NoSuchMethodError from incompatible jar version", "driver_logs"),
        ("DEPENDENCY_MISSING", "ModuleNotFoundError: No module named demo_lib", "driver_logs"),
        ("BAD_INPUT_DATA", "CSV malformed; schema mismatch with corrupt record", "executor_logs"),
        ("HDFS_FULL", "No space left on device in HDFS local dirs are full", "executor_logs"),
        ("DB_CONNECTION_FAILURE", "PSQLException JDBC connection refused for database host", "executor_logs"),
        ("DB_LOCK_TIMEOUT", "PostgreSQL lock timeout waiting for lock on relation", "db"),
        ("DB_PARTITION_HOTSPOT", "JDBC partitionColumn has numPartitions=1 lowerBound upperBound hotspot", "db"),
        ("DB_LARGE_JOIN_SPILL", "Large join caused hash join spill to temp file and work_mem pressure", "db"),
        ("DB_BAD_SQL_PLAN", "EXPLAIN JSON shows sequential scan and nested loop bad join order", "db"),
        ("DB_QUERY_PERFORMANCE", "Slow query exceeded threshold with db wait event IO:DataFileRead", "db"),
        ("DB_MISSING_INDEX", "Missing index recommendation after seq scan over orders", "db"),
        ("LIVY_SESSION_FAILURE", "Livy session failed while starting Spark batch", "controller_logs"),
        ("BOOTSTRAP_FAILURE", "Bootstrap action failed with exit code 1", "controller_logs"),
        ("CLUSTER_CAPACITY", "YARN pending containers due to insufficient capacity", "metrics"),
        (
            "METASTORE_ERROR",
            "EntityNotFoundException: Table orders not found in database analytics in Glue Data Catalog",
            "driver_logs",
        ),
        ("RUNNING_JOB_DATA_DELAY", "Still running with active stage long-tail tasks and oversized partition", "spark"),
        ("RUNNING_JOB_RESOURCE_DELAY", "Still running with pending containers and resource pressure", "metrics"),
        ("RUNNING_JOB_DB_DELAY", "Spark JDBC stage is active and database query has been active 900 seconds", "db"),
        ("EKS_DRIVER_POD_FAILED", "EKS driver pod failed: pod driver phase=Failed reason=Error", "kubernetes"),
        ("EKS_EXECUTOR_POD_EVICTED", "EKS executor pod evicted: pod exec-1 phase=Failed reason=Evicted", "kubernetes"),
        ("EKS_POD_PENDING", "EKS pod pending: pod driver phase=Pending pending_reason=Unschedulable", "kubernetes"),
        ("EKS_IMAGE_PULL_FAILURE", "EKS image pull failure: pod driver waiting reason ImagePullBackOff", "kubernetes"),
    ],
)
def test_classifier_fixture_categories(expected_category, text, source):
    result = classify_evidence([ev(text, source=source)])

    assert result.primary_finding.category == expected_category
    assert result.primary_finding.evidence_ids == ["ev-001"]
    assert result.primary_finding.affected_component
    assert result.primary_finding.summary
    assert 0 < result.primary_finding.confidence <= 1


def test_unknown_fallback_when_no_rule_matches():
    result = classify_evidence([ev("ordinary spark progress update", source="spark")])

    assert result.primary_finding.category == "UNKNOWN"
    assert result.primary_finding.confidence == 0.1
    assert result.primary_finding.evidence_ids == ["ev-001"]
    assert result.warnings == ["No classifier rules matched the supplied evidence."]


def test_source_uri_does_not_turn_generic_not_found_into_s3_path_missing():
    result = classify_evidence([
        ev(
            "Configuration: resource-types.xml not found",
            source="driver_logs",
            source_uri="s3://harrier-demo-logs/emr/j-123/steps/s-123/stderr.gz",
        )
    ])

    assert result.primary_finding.category == "UNKNOWN"


def test_unrelated_not_found_near_s3_output_path_is_not_s3_path_missing():
    result = classify_evidence([
        ev(
            "Configuration: resource-types.xml not found\n"
            "Saving diagnostics to s3://harrier-demo-logs/emr/j-123/steps/s-123/output",
            source="driver_logs",
        )
    ])

    assert result.primary_finding.category == "UNKNOWN"


def test_classifier_ignores_demo_slug_without_access_denied_error():
    result = classify_evidence([
        ev(
            "spark-submit --arg --denied-input "
            "s3://demo-bucket/blocked/s3_access_denied/run/input.csv",
            source="executor_logs",
        )
    ])

    assert result.primary_finding.category == "UNKNOWN"


def test_log_scanner_ignores_launch_container_memory_handlers():
    result = scan_log_text(
        text=(
            "$JAVA_HOME/bin/java -server -Xmx2048m "
            "'-XX:OnOutOfMemoryError=kill -9 %p' "
            "--arg '--denied-input' "
            "--arg 's3://demo-bucket/blocked/s3_access_denied/run/input.csv' "
            "CLASSPATH=/usr/share/aws/redshift/jdbc/RedshiftJDBC.jar"
        ),
        source="executor_logs",
        source_uri="s3://logs/container/launch_container.sh.gz",
    )

    assert result.evidence == []


def test_log_scanner_still_matches_real_out_of_memory_errors():
    result = scan_log_text(
        text="executor 3 failed with java.lang.OutOfMemoryError: Java heap space",
        source="executor_logs",
        source_uri="s3://logs/container/stderr.gz",
    )

    assert [item.signal for item in result.evidence] == [
        "Log contains an out-of-memory or YARN memory kill signal."
    ]


def test_driver_logs_observing_executor_oom_do_not_create_driver_oom():
    result = classify_evidence([
        ev(
            "ExecutorLostFailure: executor 0 java.lang.OutOfMemoryError: Java heap space; "
            "container killed by YARN for exceeding physical memory",
            source="driver_logs",
            source_uri="s3://logs/container_01_000001/stderr.gz",
        )
    ])

    assert result.primary_finding.category == "EXECUTOR_OOM"
    assert "DRIVER_OOM" not in {finding.category for finding in result.findings}


def test_confidence_increases_with_multiple_evidence_items():
    one = classify_evidence(
        [
            ev(
                "AccessDenied while reading s3://demo-bucket/raw/events.csv",
                source="executor_logs",
                evidence_id="ev-001",
            )
        ]
    )
    two = classify_evidence(
        [
            ev(
                "AccessDenied while reading s3://demo-bucket/raw/events.csv",
                source="executor_logs",
                evidence_id="ev-001",
            ),
            ev(
                "403 forbidden for s3://demo-bucket/raw/events.csv",
                source="driver_logs",
                evidence_id="ev-002",
            ),
        ]
    )

    assert one.primary_finding.category == "S3_ACCESS_DENIED"
    assert two.primary_finding.category == "S3_ACCESS_DENIED"
    assert two.primary_finding.confidence > one.primary_finding.confidence
    assert two.primary_finding.evidence_ids == ["ev-001", "ev-002"]


def test_findings_are_ordered_by_severity_and_confidence():
    result = classify_evidence(
        [
            ev(
                "AccessDenied while reading s3://demo-bucket/raw/events.csv",
                source="executor_logs",
                severity="high",
                evidence_id="ev-001",
            ),
            ev(
                "executor 2 java.lang.OutOfMemoryError: Java heap space",
                source="executor_logs",
                severity="critical",
                evidence_id="ev-002",
            ),
        ]
    )

    assert [finding.category for finding in result.findings[:2]] == [
        "EXECUTOR_OOM",
        "S3_ACCESS_DENIED",
    ]
