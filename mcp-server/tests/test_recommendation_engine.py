import pytest

from harrier_mcp.models.finding import Finding, FindingCategory
from harrier_mcp.recommendations.engine import recommend_for_finding, recommend_for_findings


def finding(
    category: FindingCategory,
    *,
    finding_id: str = "finding-001",
    evidence_ids: list[str] | None = None,
    severity: str = "high",
    confidence: float = 0.85,
) -> Finding:
    return Finding(
        finding_id=finding_id,
        category=category,
        severity=severity,
        confidence=confidence,
        summary=f"Test finding for {category}",
        evidence_ids=evidence_ids or ["ev-001", "ev-002"],
        affected_component="test-component",
    )


# ---------------------------------------------------------------------------
# Every category produces at least one recommendation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "category",
    [
        "EXECUTOR_OOM",
        "DRIVER_OOM",
        "MEMORY_OVERHEAD",
        "EXECUTOR_LOST",
        "DATA_SKEW",
        "SHUFFLE_SPILL",
        "RUNNING_JOB_DATA_DELAY",
        "RUNNING_JOB_RESOURCE_DELAY",
        "RUNNING_JOB_DB_DELAY",
        "S3_ACCESS_DENIED",
        "KMS_ACCESS_DENIED",
        "S3_PATH_MISSING",
        "DEPENDENCY_MISSING",
        "DEPENDENCY_VERSION_CONFLICT",
        "BAD_INPUT_DATA",
        "HDFS_FULL",
        "DB_CONNECTION_FAILURE",
        "DB_LOCK_TIMEOUT",
        "DB_PARTITION_HOTSPOT",
        "DB_LARGE_JOIN_SPILL",
        "DB_BAD_SQL_PLAN",
        "DB_QUERY_PERFORMANCE",
        "DB_MISSING_INDEX",
        "LIVY_SESSION_FAILURE",
        "BOOTSTRAP_FAILURE",
        "CLUSTER_CAPACITY",
        "OUTPUT_PATH_CONFLICT",
        "PYTHON_WORKER_CRASH",
        "METASTORE_ERROR",
        "UNKNOWN",
    ],
)
def test_every_category_returns_at_least_one_recommendation(category):
    recs = recommend_for_finding(finding(category))
    assert len(recs) >= 1, f"{category} produced no recommendations"


# ---------------------------------------------------------------------------
# Field completeness — every recommendation must have required fields filled
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "category",
    [
        "EXECUTOR_OOM",
        "DRIVER_OOM",
        "S3_ACCESS_DENIED",
        "KMS_ACCESS_DENIED",
        "DB_MISSING_INDEX",
        "METASTORE_ERROR",
        "DEPENDENCY_MISSING",
        "CLUSTER_CAPACITY",
        "UNKNOWN",
    ],
)
def test_recommendations_have_required_fields(category):
    for rec in recommend_for_finding(finding(category)):
        assert rec.recommendation_id, "recommendation_id must not be empty"
        assert rec.type, "type must not be empty"
        assert rec.title, "title must not be empty"
        assert rec.reason, "reason must not be empty"
        assert rec.risk in ("low", "medium", "high"), "risk must be low/medium/high"
        assert isinstance(rec.pr_ready, bool), "pr_ready must be bool"
        assert isinstance(rec.validation_steps, list), "validation_steps must be list"
        assert isinstance(rec.rollback_steps, list), "rollback_steps must be list"


# ---------------------------------------------------------------------------
# Validation and rollback presence
# ---------------------------------------------------------------------------

def test_pr_ready_recommendations_have_validation_steps():
    for category in ["EXECUTOR_OOM", "DRIVER_OOM", "S3_ACCESS_DENIED", "DB_MISSING_INDEX", "METASTORE_ERROR"]:
        for rec in recommend_for_finding(finding(category)):
            if rec.pr_ready:
                assert rec.validation_steps, (
                    f"{category} rec '{rec.recommendation_id}' is pr_ready but has no validation_steps"
                )


def test_mutating_recommendations_have_rollback_steps():
    """All recommendations with risk=medium or high must have rollback steps."""
    categories = [
        "EXECUTOR_OOM",
        "DRIVER_OOM",
        "DATA_SKEW",
        "RUNNING_JOB_RESOURCE_DELAY",
        "DB_LOCK_TIMEOUT",
        "DB_LARGE_JOIN_SPILL",
        "DB_BAD_SQL_PLAN",
        "HDFS_FULL",
        "DEPENDENCY_VERSION_CONFLICT",
    ]
    for category in categories:
        for rec in recommend_for_finding(finding(category)):
            if rec.risk in ("medium", "high") and rec.pr_ready:
                assert rec.rollback_steps, (
                    f"{category} rec '{rec.recommendation_id}' risk={rec.risk} "
                    "and pr_ready=True but has no rollback_steps"
                )


# ---------------------------------------------------------------------------
# Safety: no recommendation directly mutates production
# ---------------------------------------------------------------------------

def test_no_recommendation_applies_changes_directly():
    """Recommendations must not contain imperative mutation commands."""
    dangerous_phrases = [
        "apply now",
        "execute immediately",
        "run in production",
        "kubectl apply",
        "terraform apply",
        "aws iam put-role-policy",
        "create index",
        "drop index",
        "drop table",
        "alter table",
        "truncate table",
        "delete from",
        "update set",
        "insert into",
        "set enable_seqscan",
    ]
    all_categories: list[FindingCategory] = [
        "EXECUTOR_OOM", "DRIVER_OOM", "MEMORY_OVERHEAD", "EXECUTOR_LOST",
        "DATA_SKEW", "SHUFFLE_SPILL", "RUNNING_JOB_DATA_DELAY", "RUNNING_JOB_RESOURCE_DELAY",
        "RUNNING_JOB_DB_DELAY", "S3_ACCESS_DENIED", "KMS_ACCESS_DENIED", "S3_PATH_MISSING",
        "DEPENDENCY_MISSING", "DEPENDENCY_VERSION_CONFLICT", "BAD_INPUT_DATA", "HDFS_FULL",
        "DB_CONNECTION_FAILURE", "DB_LOCK_TIMEOUT", "DB_PARTITION_HOTSPOT", "DB_LARGE_JOIN_SPILL",
        "DB_BAD_SQL_PLAN", "DB_QUERY_PERFORMANCE", "DB_MISSING_INDEX", "LIVY_SESSION_FAILURE",
        "BOOTSTRAP_FAILURE", "CLUSTER_CAPACITY", "OUTPUT_PATH_CONFLICT", "PYTHON_WORKER_CRASH",
        "METASTORE_ERROR", "UNKNOWN",
    ]
    for category in all_categories:
        for rec in recommend_for_finding(finding(category)):
            patch_hint_text = ""
            if rec.patch_hint:
                patch_hint_text = " ".join(
                    [rec.patch_hint.file or "", *rec.patch_hint.changes]
                )
            all_text = " ".join(
                [
                    rec.title.lower(),
                    rec.reason.lower(),
                    " ".join(rec.validation_steps).lower(),
                    " ".join(rec.rollback_steps).lower(),
                    patch_hint_text.lower(),
                ]
            )
            for phrase in dangerous_phrases:
                assert phrase not in all_text, (
                    f"Recommendation '{rec.recommendation_id}' ({category}) contains "
                    f"dangerous phrase: '{phrase}'"
                )


# ---------------------------------------------------------------------------
# recommendation_ids are scoped to the finding_id
# ---------------------------------------------------------------------------

def test_recommendation_ids_are_scoped_to_finding_id():
    f = finding("EXECUTOR_OOM", finding_id="finding-042")
    for rec in recommend_for_finding(f):
        assert rec.recommendation_id.startswith("finding-042-"), (
            f"Expected rec ID to be scoped to finding-042, got {rec.recommendation_id!r}"
        )


def test_different_findings_produce_different_ids():
    f1 = finding("EXECUTOR_OOM", finding_id="finding-001")
    f2 = finding("DRIVER_OOM", finding_id="finding-002")
    ids1 = {rec.recommendation_id for rec in recommend_for_finding(f1)}
    ids2 = {rec.recommendation_id for rec in recommend_for_finding(f2)}
    assert ids1.isdisjoint(ids2), "Two different findings produced overlapping recommendation IDs"


# ---------------------------------------------------------------------------
# Evidence IDs are referenced in the reason text
# ---------------------------------------------------------------------------

def test_evidence_ids_referenced_in_reason():
    f = finding("S3_ACCESS_DENIED", evidence_ids=["ev-abc", "ev-def"])
    recs = recommend_for_finding(f)
    assert any("ev-abc" in rec.reason for rec in recs), (
        "Evidence ID 'ev-abc' should appear in at least one recommendation reason"
    )


def test_no_evidence_ids_produces_clean_reason():
    f = finding("EXECUTOR_OOM", evidence_ids=[])
    recs = recommend_for_finding(f)
    assert all(rec.reason for rec in recs), "reason must never be empty even with no evidence IDs"


# ---------------------------------------------------------------------------
# Patch hints present for key categories
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "category",
    ["EXECUTOR_OOM", "DRIVER_OOM", "S3_ACCESS_DENIED", "KMS_ACCESS_DENIED", "DB_MISSING_INDEX",
     "DB_PARTITION_HOTSPOT", "CLUSTER_CAPACITY", "METASTORE_ERROR"],
)
def test_key_categories_have_at_least_one_patch_hint(category):
    recs = recommend_for_finding(finding(category))
    has_hint = any(rec.patch_hint is not None for rec in recs)
    assert has_hint, f"{category} should have at least one recommendation with a patch_hint"


def test_patch_hint_has_changes_list():
    for rec in recommend_for_finding(finding("EXECUTOR_OOM")):
        if rec.patch_hint is not None:
            assert rec.patch_hint.changes, "patch_hint.changes must not be empty"


# ---------------------------------------------------------------------------
# Running-job categories work without a terminal failure
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "category",
    ["RUNNING_JOB_DATA_DELAY", "RUNNING_JOB_RESOURCE_DELAY", "RUNNING_JOB_DB_DELAY"],
)
def test_running_job_categories_produce_recommendations(category):
    recs = recommend_for_finding(finding(category, severity="high", confidence=0.9))
    assert len(recs) >= 1
    assert all(rec.recommendation_id for rec in recs)


@pytest.mark.parametrize(
    "category",
    [
        "S3_PATH_MISSING",
        "DEPENDENCY_MISSING",
        "RUNNING_JOB_DATA_DELAY",
        "RUNNING_JOB_RESOURCE_DELAY",
        "RUNNING_JOB_DB_DELAY",
        "DB_BAD_SQL_PLAN",
        "OUTPUT_PATH_CONFLICT",
    ],
)
def test_orchestration_categories_include_dag_pr_suggestion(category):
    recs = recommend_for_finding(finding(category))
    dag_recs = [rec for rec in recs if rec.type == "DAG"]

    assert dag_recs, f"{category} should include a DAG recommendation"
    assert all(rec.pr_ready for rec in dag_recs)
    assert all(rec.patch_hint is not None for rec in dag_recs)
    assert all((rec.patch_hint.file or "").startswith("dags/") for rec in dag_recs)
    assert any(
        "dag" in f"{rec.title} {rec.reason}".lower()
        or "airflow" in f"{rec.title} {rec.reason}".lower()
        for rec in dag_recs
    )


# ---------------------------------------------------------------------------
# recommend_for_findings deduplicates across multiple findings
# ---------------------------------------------------------------------------

def test_recommend_for_findings_deduplicates():
    findings_list = [
        finding("EXECUTOR_OOM", finding_id="finding-001"),
        finding("DRIVER_OOM", finding_id="finding-002"),
    ]
    recs = recommend_for_findings(findings_list)
    ids = [rec.recommendation_id for rec in recs]
    assert len(ids) == len(set(ids)), "recommend_for_findings should not produce duplicate IDs"


def test_recommend_for_findings_empty_list():
    assert recommend_for_findings([]) == []


def test_recommend_for_findings_single_finding():
    f = finding("UNKNOWN", finding_id="finding-001")
    recs = recommend_for_findings([f])
    assert len(recs) >= 1


# ---------------------------------------------------------------------------
# Type field matches expected recommendation type per category
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("category", "expected_type"),
    [
        ("EXECUTOR_OOM", "SPARK_CONFIG"),
        ("DRIVER_OOM", "SPARK_CONFIG"),
        ("S3_ACCESS_DENIED", "IAM"),
        ("KMS_ACCESS_DENIED", "KMS"),
        ("DEPENDENCY_MISSING", "DEPENDENCY"),
        ("DEPENDENCY_VERSION_CONFLICT", "DEPENDENCY"),
        ("DB_MISSING_INDEX", "DB"),
        ("DB_BAD_SQL_PLAN", "DB"),
        ("DB_PARTITION_HOTSPOT", "DB"),
        ("DB_CONNECTION_FAILURE", "DB"),
        ("METASTORE_ERROR", "RUNBOOK"),
        ("BOOTSTRAP_FAILURE", "RUNBOOK"),
        ("UNKNOWN", "RUNBOOK"),
    ],
)
def test_primary_recommendation_type(category, expected_type):
    recs = recommend_for_finding(finding(category))
    assert recs[0].type == expected_type, (
        f"{category}: expected primary type {expected_type!r}, got {recs[0].type!r}"
    )


@pytest.mark.parametrize(
    "category",
    ["HDFS_FULL", "DB_CONNECTION_FAILURE", "DB_LOCK_TIMEOUT", "LIVY_SESSION_FAILURE", "UNKNOWN"],
)
def test_operational_categories_are_not_pr_ready(category):
    recs = recommend_for_finding(finding(category))
    assert recs
    assert not any(rec.pr_ready for rec in recs)


def test_unknown_recommendations_include_archive_workflow():
    recs = recommend_for_finding(finding("UNKNOWN"))
    assert any("archive" in rec.title.lower() for rec in recs)
    assert any("archive_known_issue.py" in " ".join(rec.validation_steps) for rec in recs)


def test_metastore_error_has_runbook_and_code_recommendations():
    recs = recommend_for_finding(finding("METASTORE_ERROR"))

    assert [rec.type for rec in recs] == ["RUNBOOK", "CODE"]
    assert recs[0].pr_ready is False
    assert recs[1].pr_ready is True
    assert recs[1].patch_hint is not None
    assert "database" in recs[0].title.lower()
    assert "table" in recs[1].title.lower()
