import io
import json
from datetime import datetime, timezone
from typing import Any

from harrier_mcp.analyzers.cloudwatch_metrics import CloudWatchMetricCollectionResult
from harrier_mcp.analyzers.code_analyzer import CodeAnalysisResult
from harrier_mcp.analyzers.emr_collector import (
    ClusterDetails,
    StepDetails,
    StatusSummary,
    Timeline,
)
from harrier_mcp.analyzers.s3_log_collector import S3LogCollectionResult
from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.investigation import TimeWindow
from harrier_mcp.models.recommendation import Recommendation
from harrier_mcp.storage.local import LocalInvestigationStore, MemoryInvestigationStore
from harrier_mcp.tools.get_evidence import get_evidence
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.start_investigation import (
    InvestigationServices,
    _parse_db_uri,
    _extract_jdbc_table,
    _db_finding_to_finding,
    start_emr_investigation,
)


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
CLUSTER_ID = "j-1234567890ABC"
STEP_ID = "s-1234567890ABC"
START = datetime(2026, 5, 27, 1, 0, tzinfo=timezone.utc)
END = datetime(2026, 5, 27, 1, 30, tzinfo=timezone.utc)


def test_mocked_emr_incident_returns_evidence_root_cause_and_recommendations():
    store = MemoryInvestigationStore()
    emr = FakeEMRCollector()
    s3_logs = FakeS3LogCollector(
        evidence=[
            EvidenceItem(
                id="ev-log-001",
                source="executor_logs",
                severity="high",
                signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                redacted=True,
            )
        ]
    )
    cloudwatch = FakeCloudWatchCollector()
    services = InvestigationServices(
        emr_collector=emr,
        s3_log_collector=s3_logs,
        cloudwatch_collector=cloudwatch,
        store=store,
        investigation_id_factory=lambda: "inv-test-001",
    )

    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
            "time_window": {"start": START, "end": END},
        },
        services=services,
    )

    assert response.investigation_id == "inv-test-001"
    assert response.root_cause.category == "S3_ACCESS_DENIED"
    assert response.evidence_summary[0].source == "executor_logs"
    assert response.recommendations[0].type == "IAM"
    assert emr.cluster_called is True
    assert emr.step_called is True
    assert s3_logs.called_with["deploy_mode"] == "cluster"
    assert cloudwatch.called_with["time_window"].start == START

    report = get_investigation_report(
        {"investigation_id": response.investigation_id},
        store=store,
    )
    assert report.executive_summary.startswith("Harrier identified S3_ACCESS_DENIED")
    assert report.findings[0]["category"] == "S3_ACCESS_DENIED"
    assert report.recommendations[0]["type"] == "IAM"
    assert report.validation_steps
    assert report.rollback_plan

    filtered = get_evidence(
        {
            "investigation_id": response.investigation_id,
            "evidence_type": "executor_logs",
            "severity": "high",
        },
        store=store,
    )
    assert [item.id for item in filtered.evidence] == ["ev-log-001"]
    assert filtered.evidence[0].linked_finding == "finding-001"


def test_application_id_without_step_id_uses_collectors():
    store = MemoryInvestigationStore()
    emr = FakeEMRCollector()
    s3_logs = FakeS3LogCollector(
        evidence=[
            EvidenceItem(
                id="ev-log-001",
                source="executor_logs",
                severity="high",
                signal="executor 1 java.lang.OutOfMemoryError: Java heap space",
                excerpt="executor 1 java.lang.OutOfMemoryError: Java heap space",
                redacted=True,
            )
        ]
    )
    services = InvestigationServices(
        emr_collector=emr,
        s3_log_collector=s3_logs,
        cloudwatch_collector=FakeCloudWatchCollector(),
        store=store,
        investigation_id_factory=lambda: "inv-test-app-only",
    )

    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "application_id": "application_1748300000000_0001",
            "deploy_mode": "cluster",
        },
        services=services,
    )

    assert response.root_cause.category == "EXECUTOR_OOM"
    assert emr.cluster_called is True
    assert emr.step_called is True
    assert s3_logs.called_with["step_id"] is None
    assert s3_logs.called_with["application_id"] == "application_1748300000000_0001"
    assert s3_logs.called_with["deploy_mode"] == "cluster"


def test_partial_collector_failure_stores_report_warnings():
    store = MemoryInvestigationStore()
    services = InvestigationServices(
        emr_collector=FakeEMRCollector(),
        s3_log_collector=FailingS3LogCollector(),
        cloudwatch_collector=FakeCloudWatchCollector(),
        store=store,
        investigation_id_factory=lambda: "inv-test-partial",
    )

    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
        },
        services=services,
    )

    assert response.status == "completed"
    assert response.root_cause.category == "UNKNOWN"
    assert any("S3 log collection failed" in warning for warning in response.warnings)
    assert any("CloudWatch metric collection skipped" in warning for warning in response.warnings)

    report = get_investigation_report(
        {"investigation_id": response.investigation_id},
        store=store,
    )
    assert report.evidence == []
    assert any("S3 log collection failed" in warning for warning in store.get_report("inv-test-partial").warnings)


def test_running_job_diagnostic_path_stores_report_without_terminal_failure():
    store = MemoryInvestigationStore()
    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "job_state": "running",
            "diagnostic_signals": {
                "pending_containers": 4,
                "yarn_memory_available_percent": 6,
            },
        },
        services=InvestigationServices(
            store=store,
            investigation_id_factory=lambda: "inv-test-running",
        ),
    )

    assert response.root_cause.category == "RUNNING_JOB_RESOURCE_DELAY"
    assert response.recommendations[0].type == "SPARK_CONFIG"

    report = get_investigation_report(
        {"investigation_id": "inv-test-running"},
        store=store,
    )
    assert report.findings[0]["category"] == "RUNNING_JOB_RESOURCE_DELAY"
    assert report.evidence[0].linked_finding == "finding-001"


def test_local_store_round_trips_report_between_tool_calls(tmp_path):
    services = InvestigationServices(
        emr_collector=FakeEMRCollector(),
        s3_log_collector=FakeS3LogCollector(
            evidence=[
                EvidenceItem(
                    id="ev-log-001",
                    source="executor_logs",
                    severity="high",
                    signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
                    redacted=True,
                )
            ]
        ),
        cloudwatch_collector=FakeCloudWatchCollector(),
        store=LocalInvestigationStore(tmp_path),
        investigation_id_factory=lambda: "inv-file-backed",
    )
    response = start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
            "time_window": {"start": START, "end": END},
        },
        services=services,
    )

    report = get_investigation_report(
        {"investigation_id": response.investigation_id},
        store=LocalInvestigationStore(tmp_path),
    )

    assert report.findings[0]["category"] == "S3_ACCESS_DENIED"
    assert report.evidence[0].id == "ev-log-001"


# ---------------------------------------------------------------------------
# Code analyzer wiring tests
# ---------------------------------------------------------------------------

def test_code_analyzer_called_when_repo_context_provided():
    store = MemoryInvestigationStore()
    code_ev = EvidenceItem(
        id="ev-code-001",
        source="github",
        severity="medium",
        signal="collect_call_detected",
        excerpt="df.collect()",
        redacted=True,
    )
    code_rec = Recommendation(
        recommendation_id="code-rec-001",
        type="CODE",
        title="Remove collect() call",
        reason="Pulls full dataset to driver.",
        risk="high",
        pr_ready=True,
        validation_steps=["Check task counts."],
        rollback_steps=["Revert to original."],
    )
    fake_code = FakeCodeAnalyzer(evidence=[code_ev], recommendations=[code_rec])

    start_emr_investigation(
        {
            "account_id": ACCOUNT_ID,
            "region": REGION,
            "cluster_id": CLUSTER_ID,
            "step_id": STEP_ID,
            "repo": {"owner": "acme", "name": "spark-jobs", "branch": "main"},
        },
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            code_analyzer_instance=fake_code,
            store=store,
            investigation_id_factory=lambda: "inv-code-001",
        ),
    )

    assert fake_code.called
    report = store.get_report("inv-code-001")
    evidence_ids = [e.id for e in report.evidence]
    assert "ev-code-001" in evidence_ids
    rec_ids = [r.recommendation_id for r in report.recommendations]
    assert "code-rec-001" in rec_ids


def test_code_analyzer_skipped_when_no_repo_context():
    fake_code = FakeCodeAnalyzer()
    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            code_analyzer_instance=fake_code,
            store=MemoryInvestigationStore(),
            investigation_id_factory=lambda: "inv-no-repo",
        ),
    )
    assert not fake_code.called


# ---------------------------------------------------------------------------
# DB analyzer wiring tests
# ---------------------------------------------------------------------------

def test_db_analyzer_called_when_db_connection_injected():
    store = MemoryInvestigationStore()
    db_conn = FakeDBConnection({
        "version()": [{"version": "PostgreSQL 14"}],
        "pg_locks": [
            {"pid": 101, "relation": "orders", "lock_type": "relation", "granted": False, "blocking_pid": 100}
        ],
    })

    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            db_connection=db_conn,
            store=store,
            investigation_id_factory=lambda: "inv-db-001",
        ),
    )

    assert db_conn.closed
    report = store.get_report("inv-db-001")
    categories = [f.category for f in report.findings]
    assert "DB_LOCK_TIMEOUT" in categories
    rec_types = [r.type for r in report.recommendations]
    assert "DB" in rec_types


def test_db_analyzer_skipped_when_no_database_connection():
    store = MemoryInvestigationStore()
    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            store=store,
            investigation_id_factory=lambda: "inv-no-db",
        ),
    )
    report = store.get_report("inv-no-db")
    categories = [f.category for f in report.findings]
    assert not any(c.startswith("DB_") for c in categories)


def test_db_connection_closed_after_analysis():
    db_conn = FakeDBConnection({"version()": [{"version": "PostgreSQL 14"}]})
    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            db_connection=db_conn,
            store=MemoryInvestigationStore(),
            investigation_id_factory=lambda: "inv-db-close",
        ),
    )
    assert db_conn.closed


def test_db_findings_appear_in_stored_report():
    store = MemoryInvestigationStore()
    db_conn = FakeDBConnection({
        "version()": [{"version": "PostgreSQL 14"}],
        "pg_stat_activity": [
            {
                "pid": 201,
                "state": "active",
                "wait_event_type": None,
                "wait_event": None,
                "duration_seconds": 300.0,
                "query_excerpt": "SELECT * FROM events",
                "application_name": "spark",
            }
        ],
    })
    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            db_connection=db_conn,
            store=store,
            investigation_id_factory=lambda: "inv-db-findings",
        ),
    )
    report = store.get_report("inv-db-findings")
    categories = [f.category for f in report.findings]
    assert "DB_QUERY_PERFORMANCE" in categories


# ---------------------------------------------------------------------------
# Bedrock reasoning wiring tests
# ---------------------------------------------------------------------------

def test_bedrock_reasoning_runs_when_enabled():
    store = MemoryInvestigationStore()
    bedrock = FakeBedrockClient()

    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            enable_bedrock_reasoning=True,
            bedrock_client=bedrock,
            store=store,
            investigation_id_factory=lambda: "inv-bedrock-001",
        ),
    )

    assert len(bedrock.calls) == 1
    report = store.get_report("inv-bedrock-001")
    assert report.executive_summary == "Bedrock refined summary."


def test_bedrock_skipped_when_flag_is_false():
    bedrock = FakeBedrockClient()
    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            enable_bedrock_reasoning=False,
            bedrock_client=bedrock,
            store=MemoryInvestigationStore(),
            investigation_id_factory=lambda: "inv-no-bedrock",
        ),
    )
    assert len(bedrock.calls) == 0


def test_bedrock_fallback_does_not_crash_investigation():
    class ErrorBedrockClient:
        def invoke_model(self, **kwargs):
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "rate"}}, "InvokeModel")

    store = MemoryInvestigationStore()
    start_emr_investigation(
        {"account_id": ACCOUNT_ID, "region": REGION, "cluster_id": CLUSTER_ID, "step_id": STEP_ID},
        services=InvestigationServices(
            emr_collector=FakeEMRCollector(),
            s3_log_collector=FakeS3LogCollector(evidence=[]),
            cloudwatch_collector=FakeCloudWatchCollector(),
            enable_bedrock_reasoning=True,
            bedrock_client=ErrorBedrockClient(),
            store=store,
            investigation_id_factory=lambda: "inv-bedrock-fail",
        ),
    )
    # Investigation completes even when Bedrock errors
    report = store.get_report("inv-bedrock-fail")
    assert report is not None


# ---------------------------------------------------------------------------
# Helper unit tests
# ---------------------------------------------------------------------------

def test_parse_db_uri_standard_postgresql():
    config = _parse_db_uri("postgresql://spark:secret@db.example.com:5432/analytics")
    assert config.host == "db.example.com"
    assert config.port == 5432
    assert config.database == "analytics"
    assert config.user == "spark"
    assert config.password == "secret"


def test_parse_db_uri_defaults():
    config = _parse_db_uri("postgresql://localhost/mydb")
    assert config.port == 5432
    assert config.database == "mydb"


def test_extract_jdbc_table_from_signal():
    items = [
        EvidenceItem(id="e1", source="s3", signal="SELECT * FROM orders WHERE id > 0", severity="medium")
    ]
    assert _extract_jdbc_table(items) == "orders"


def test_extract_jdbc_table_returns_none_when_no_match():
    items = [EvidenceItem(id="e1", source="s3", signal="OutOfMemoryError", severity="high")]
    assert _extract_jdbc_table(items) is None


def test_db_finding_to_finding_sets_postgresql_component():
    from harrier_mcp.analyzers.db_analyzer import DBFinding
    db_f = DBFinding(
        category="DB_LOCK_TIMEOUT",
        severity="high",
        confidence=0.9,
        summary="Lock contention detected.",
        evidence=[],
    )
    finding = _db_finding_to_finding(db_f, 1)
    assert finding.affected_component == "postgresql"
    assert finding.category == "DB_LOCK_TIMEOUT"
    assert finding.finding_id == "finding-db-001"


class FakeEMRCollector:
    def __init__(self) -> None:
        self.cluster_called = False
        self.step_called = False

    def get_cluster_details(self, account_id: str, region: str, cluster_id: str) -> ClusterDetails:
        self.cluster_called = True
        return ClusterDetails(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            name="harrier-demo",
            log_uri="s3://harrier-demo-logs/emr/",
            status=StatusSummary(timeline=Timeline(creation=START)),
        )

    def get_step_details(
        self,
        account_id: str,
        region: str,
        cluster_id: str,
        step_id: str | None,
    ) -> StepDetails:
        self.step_called = True
        return StepDetails(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            step_id=step_id,
            name="failed step",
            status=StatusSummary(state="FAILED", timeline=Timeline(start=START, end=END)),
            inferred_deploy_mode="cluster",
            application_id="application_1748300000000_0001",
            job_state="failed",
        )


class FakeS3LogCollector:
    def __init__(self, evidence: list[EvidenceItem]) -> None:
        self.evidence = evidence
        self.called_with = {}

    def collect_logs(self, **kwargs) -> S3LogCollectionResult:
        self.called_with = kwargs
        return S3LogCollectionResult(
            bucket="harrier-demo-logs",
            prefix="emr",
            cluster_prefix="emr/j-1234567890ABC",
            cluster_id=kwargs["cluster_id"],
            step_id=kwargs["step_id"],
            application_id=kwargs["application_id"],
            requested_deploy_mode=kwargs["deploy_mode"],
            inferred_deploy_mode=kwargs["deploy_mode"],
            evidence=self.evidence,
        )


class FailingS3LogCollector:
    def collect_logs(self, **kwargs) -> S3LogCollectionResult:
        raise RuntimeError("simulated S3 failure")


# ---------------------------------------------------------------------------
# Fake code analyzer
# ---------------------------------------------------------------------------

class FakeCodeAnalyzer:
    def __init__(self, evidence: list[EvidenceItem] | None = None, recommendations: list[Recommendation] | None = None):
        self.called = False
        self._evidence = evidence or []
        self._recommendations = recommendations or []

    def analyze(self, repo, job_files, log_evidence) -> CodeAnalysisResult:
        self.called = True
        return CodeAnalysisResult(
            repo_owner=repo.owner,
            repo_name=repo.name,
            repo_ref=repo.branch,
            evidence=self._evidence,
            recommendations=self._recommendations,
        )


# ---------------------------------------------------------------------------
# Fake DB connection
# ---------------------------------------------------------------------------

class FakeDBConnection:
    """Returns configurable row sets for known query keywords."""

    def __init__(self, responses: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self._responses = responses or {}
        self.closed = False

    def execute_query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        for key, rows in self._responses.items():
            if key in sql:
                return rows
        return []

    def close(self) -> None:
        self.closed = True


# ---------------------------------------------------------------------------
# Fake Bedrock client
# ---------------------------------------------------------------------------

def _bedrock_response_bytes(output_dict: dict) -> bytes:
    return json.dumps({"content": [{"type": "text", "text": json.dumps(output_dict)}]}).encode()


class FakeBedrockClient:
    def __init__(self, output_dict: dict | None = None):
        self.calls: list[dict] = []
        self._output = output_dict or {
            "executive_summary": "Bedrock refined summary.",
            "root_cause_narrative": "Bedrock root cause.",
            "recommendations": [],
        }

    def invoke_model(self, *, modelId: str, body: str, contentType: str, accept: str) -> dict[str, Any]:
        self.calls.append({"modelId": modelId})
        return {"body": io.BytesIO(_bedrock_response_bytes(self._output))}


class FakeCloudWatchCollector:
    def __init__(self) -> None:
        self.called_with = {}

    def collect_metrics(
        self,
        account_id: str,
        region: str,
        cluster_id: str,
        time_window: TimeWindow,
        *,
        log_timestamps=None,
    ) -> CloudWatchMetricCollectionResult:
        self.called_with = {
            "account_id": account_id,
            "region": region,
            "cluster_id": cluster_id,
            "time_window": time_window,
            "log_timestamps": log_timestamps,
        }
        return CloudWatchMetricCollectionResult(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
            start=time_window.start,
            end=time_window.end,
        )
