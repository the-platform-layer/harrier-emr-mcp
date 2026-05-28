"""Read-only PostgreSQL diagnostics analyzer for Harrier EMR investigations.

Connects to a PostgreSQL database using credentials resolved from Secrets
Manager or a plain config dict, queries system catalog and statistics views,
and returns structured findings for DB-related EMR/Spark JDBC failures.

Safety invariants:
- Only SELECT queries are issued; the connection is opened in read-only mode.
- No writes, DDL, session kills, or VACUUM/ANALYZE are executed.
- Credential material is never stored in findings or recommendations.
- All findings are advisory — no changes are applied.
"""

from __future__ import annotations

import json
import re
import textwrap
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import FindingCategory
from harrier_mcp.models.recommendation import PatchHint, Recommendation


# ---------------------------------------------------------------------------
# DB connection config
# ---------------------------------------------------------------------------

class DBConfig(BaseModel):
    host: str
    port: int = 5432
    database: str
    user: str
    password: str = Field(default="", repr=False)
    connect_timeout_seconds: int = 5
    statement_timeout_ms: int = 10_000


# ---------------------------------------------------------------------------
# DB connection protocol (allows mocking without importing psycopg2)
# ---------------------------------------------------------------------------

@runtime_checkable
class DBConnection(Protocol):
    def execute_query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]: ...
    def close(self) -> None: ...


# ---------------------------------------------------------------------------
# Result models
# ---------------------------------------------------------------------------

DBWarningCode = Literal[
    "CONNECTION_FAILURE",
    "QUERY_TIMEOUT",
    "PERMISSION_DENIED",
    "CREDENTIAL_ERROR",
    "UNSUPPORTED_VERSION",
    "PARSE_ERROR",
]


class DBWarning(BaseModel):
    code: DBWarningCode
    message: str
    recoverable: bool = True


class ActiveQuery(BaseModel):
    pid: int
    state: str
    wait_event_type: str | None = None
    wait_event: str | None = None
    duration_seconds: float | None = None
    query_excerpt: str | None = None
    application_name: str | None = None


class LockInfo(BaseModel):
    pid: int
    relation: str | None = None
    lock_type: str | None = None
    granted: bool = True
    blocking_pid: int | None = None


class TableStats(BaseModel):
    schema_name: str
    table_name: str
    row_estimate: int | None = None
    seq_scans: int | None = None
    index_scans: int | None = None
    dead_tuples: int | None = None
    last_analyze: datetime | None = None


class ExplainNode(BaseModel):
    node_type: str
    rows_estimate: int | None = None
    actual_rows: int | None = None
    actual_loops: int | None = None
    cost: float | None = None
    plan_rows_off: bool = False
    seq_scan: bool = False
    nested_loop: bool = False


class DBDiagnostics(BaseModel):
    connected: bool = False
    server_version: str | None = None
    active_queries: list[ActiveQuery] = Field(default_factory=list)
    locks: list[LockInfo] = Field(default_factory=list)
    table_stats: list[TableStats] = Field(default_factory=list)
    explain_nodes: list[ExplainNode] = Field(default_factory=list)
    warnings: list[DBWarning] = Field(default_factory=list)


class DBFinding(BaseModel):
    category: FindingCategory
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)


class DBAnalysisResult(BaseModel):
    diagnostics: DBDiagnostics = Field(default_factory=DBDiagnostics)
    findings: list[DBFinding] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    warnings: list[DBWarning] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# psycopg2 adapter (real implementation; replaced by mock in tests)
# ---------------------------------------------------------------------------

class Psycopg2Connection:
    """Thin read-only wrapper around a psycopg2 connection."""

    def __init__(self, config: DBConfig) -> None:
        try:
            import psycopg2  # type: ignore[import]
            import psycopg2.extras  # type: ignore[import]
        except ImportError as exc:
            raise RuntimeError(
                "psycopg2 is required for live DB diagnostics: pip install psycopg2-binary"
            ) from exc

        options = (
            f"-c default_transaction_read_only=on "
            f"-c statement_timeout={config.statement_timeout_ms}"
        )
        self._conn = psycopg2.connect(
            host=config.host,
            port=config.port,
            dbname=config.database,
            user=config.user,
            password=config.password,
            connect_timeout=config.connect_timeout_seconds,
            options=options,
            cursor_factory=psycopg2.extras.RealDictCursor,
        )
        self._conn.set_session(readonly=True, autocommit=True)

    def execute_query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# SQL queries (all SELECT; read-only)
# ---------------------------------------------------------------------------

_SQL_SERVER_VERSION = "SELECT version() AS version"

_SQL_ACTIVE_QUERIES = """
SELECT
    pid,
    state,
    wait_event_type,
    wait_event,
    EXTRACT(EPOCH FROM (clock_timestamp() - query_start))::numeric AS duration_seconds,
    LEFT(query, 500) AS query_excerpt,
    application_name
FROM pg_stat_activity
WHERE state != 'idle'
  AND pid != pg_backend_pid()
ORDER BY duration_seconds DESC NULLS LAST
LIMIT 50
"""

_SQL_BLOCKING_LOCKS = """
SELECT
    blocked.pid AS pid,
    blocked_rel.relname AS relation,
    blocked_lock.locktype AS lock_type,
    blocked_lock.granted AS granted,
    blocking.pid AS blocking_pid
FROM pg_catalog.pg_locks AS blocked_lock
JOIN pg_catalog.pg_stat_activity AS blocked ON blocked.pid = blocked_lock.pid
LEFT JOIN pg_catalog.pg_class AS blocked_rel ON blocked_rel.oid = blocked_lock.relation
JOIN pg_catalog.pg_locks AS blocking_lock
    ON blocking_lock.locktype = blocked_lock.locktype
    AND blocking_lock.DATABASE IS NOT DISTINCT FROM blocked_lock.DATABASE
    AND blocking_lock.relation IS NOT DISTINCT FROM blocked_lock.relation
    AND blocking_lock.page IS NOT DISTINCT FROM blocked_lock.page
    AND blocking_lock.tuple IS NOT DISTINCT FROM blocked_lock.tuple
    AND blocking_lock.virtualxid IS NOT DISTINCT FROM blocked_lock.virtualxid
    AND blocking_lock.transactionid IS NOT DISTINCT FROM blocked_lock.transactionid
    AND blocking_lock.classid IS NOT DISTINCT FROM blocked_lock.classid
    AND blocking_lock.objid IS NOT DISTINCT FROM blocked_lock.objid
    AND blocking_lock.objsubid IS NOT DISTINCT FROM blocked_lock.objsubid
    AND blocking_lock.pid != blocked_lock.pid
JOIN pg_catalog.pg_stat_activity AS blocking ON blocking.pid = blocking_lock.pid
WHERE NOT blocked_lock.granted
LIMIT 25
"""

_SQL_TABLE_STATS = """
SELECT
    n.nspname AS schema_name,
    c.relname AS table_name,
    c.reltuples::bigint AS row_estimate,
    s.seq_scan,
    s.idx_scan AS index_scans,
    s.n_dead_tup AS dead_tuples,
    s.last_analyze
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_stat_user_tables s
    ON s.relid = c.oid
WHERE c.relkind = 'r'
  AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
ORDER BY c.reltuples DESC NULLS LAST
LIMIT 30
"""

_SQL_MISSING_INDEXES = """
SELECT
    schemaname AS schema_name,
    relname AS table_name,
    seq_scan,
    seq_tup_read,
    idx_scan,
    n_live_tup AS row_estimate
FROM pg_stat_user_tables
WHERE seq_scan > 100
  AND (idx_scan = 0 OR seq_scan > idx_scan * 5)
  AND n_live_tup > 10000
ORDER BY seq_scan DESC
LIMIT 20
"""


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def analyze_db(
    connection: DBConnection,
    jdbc_table: str | None = None,
    explain_sql: str | None = None,
    log_evidence: list[EvidenceItem] | None = None,
) -> DBAnalysisResult:
    """Run read-only PostgreSQL diagnostics and return advisory findings.

    Args:
        connection: An open DBConnection (real or mock). Caller owns lifecycle.
        jdbc_table: Optional table name referenced in the JDBC Spark job, used
            to narrow table-stats and missing-index queries.
        explain_sql: Optional SELECT query to EXPLAIN (read-only plan analysis).
            Must be a SELECT; non-SELECT queries are rejected.
        log_evidence: EvidenceItem list from prior log/pattern collectors used
            to correlate JDBC log errors with live DB state.

    Returns:
        DBAnalysisResult with findings, evidence, recommendations, and warnings.
        Never mutates the database. Never stores credential material.
    """
    result = DBAnalysisResult()
    diag = result.diagnostics

    # -- server version -------------------------------------------------------
    try:
        rows = connection.execute_query(_SQL_SERVER_VERSION)
        if rows:
            diag.server_version = str(rows[0].get("version", ""))[:120]
        diag.connected = True
    except Exception as exc:
        result.warnings.append(DBWarning(code="CONNECTION_FAILURE", message=_safe_msg(exc)))
        _add_connection_failure_finding(result, str(exc))
        return result

    # -- active queries -------------------------------------------------------
    try:
        rows = connection.execute_query(_SQL_ACTIVE_QUERIES)
        for row in rows:
            diag.active_queries.append(
                ActiveQuery(
                    pid=int(row.get("pid", 0)),
                    state=str(row.get("state", "")),
                    wait_event_type=_opt_str(row.get("wait_event_type")),
                    wait_event=_opt_str(row.get("wait_event")),
                    duration_seconds=_opt_float(row.get("duration_seconds")),
                    query_excerpt=_redact_query(str(row.get("query_excerpt", ""))),
                    application_name=_opt_str(row.get("application_name")),
                )
            )
    except Exception as exc:
        result.warnings.append(DBWarning(code="QUERY_TIMEOUT", message=_safe_msg(exc), recoverable=True))

    # -- lock tree ------------------------------------------------------------
    try:
        rows = connection.execute_query(_SQL_BLOCKING_LOCKS)
        for row in rows:
            diag.locks.append(
                LockInfo(
                    pid=int(row.get("pid", 0)),
                    relation=_opt_str(row.get("relation")),
                    lock_type=_opt_str(row.get("lock_type")),
                    granted=bool(row.get("granted", False)),
                    blocking_pid=_opt_int(row.get("blocking_pid")),
                )
            )
    except Exception as exc:
        result.warnings.append(DBWarning(code="PERMISSION_DENIED", message=_safe_msg(exc), recoverable=True))

    # -- table stats ----------------------------------------------------------
    try:
        rows = connection.execute_query(_SQL_TABLE_STATS)
        for row in rows:
            diag.table_stats.append(
                TableStats(
                    schema_name=str(row.get("schema_name", "public")),
                    table_name=str(row.get("table_name", "")),
                    row_estimate=_opt_int(row.get("row_estimate")),
                    seq_scans=_opt_int(row.get("seq_scan")),
                    index_scans=_opt_int(row.get("index_scans")),
                    dead_tuples=_opt_int(row.get("dead_tuples")),
                    last_analyze=_opt_datetime(row.get("last_analyze")),
                )
            )
    except Exception as exc:
        result.warnings.append(DBWarning(code="QUERY_TIMEOUT", message=_safe_msg(exc), recoverable=True))

    # -- missing indexes ------------------------------------------------------
    _detect_missing_indexes(connection, result, jdbc_table)

    # -- EXPLAIN analysis -----------------------------------------------------
    if explain_sql is not None:
        _run_explain(connection, explain_sql, result)

    # -- classify findings from live diagnostics ------------------------------
    _classify_lock_timeout(result)
    _classify_long_running_query(result)
    _classify_jdbc_partition_hotspot(result, jdbc_table, log_evidence or [])
    _classify_large_join_spill(result)
    _classify_query_performance(result)

    return result


# ---------------------------------------------------------------------------
# Finding classifiers
# ---------------------------------------------------------------------------

def _classify_lock_timeout(result: DBAnalysisResult) -> None:
    blocking = [lk for lk in result.diagnostics.locks if not lk.granted]
    if not blocking:
        return

    ev = _make_evidence(
        source="pg_locks",
        signal="blocking_lock_detected",
        severity="high",
        excerpt=f"{len(blocking)} session(s) waiting on locks. "
                f"Blocking PID(s): {', '.join(str(lk.blocking_pid) for lk in blocking if lk.blocking_pid)}.",
    )
    result.evidence.append(ev)

    finding = DBFinding(
        category="DB_LOCK_TIMEOUT",
        severity="high",
        confidence=0.9,
        summary=(
            f"{len(blocking)} query/session(s) blocked by lock contention. "
            "Long-held locks can stall Spark JDBC reads/writes indefinitely."
        ),
        evidence=[ev],
        recommendations=[
            Recommendation(
                recommendation_id=f"db-lock-{ev.id[:8]}",
                type="DB",
                title="Resolve PostgreSQL lock contention blocking the Spark JDBC stage",
                reason=(
                    f"{len(blocking)} session(s) are waiting on locks (evidence: {ev.id}). "
                    "Identify and terminate or wait out the blocking transaction."
                ),
                risk="medium",
                pr_ready=False,
                validation_steps=[
                    "Re-query pg_stat_activity after the blocking transaction ends and "
                    "confirm waiting sessions clear.",
                    "Re-run the failing Spark step and confirm no JDBC timeout.",
                    "Review application commit patterns to shorten transaction hold times.",
                ],
                rollback_steps=[
                    "No schema changes are proposed — this is an operational recommendation.",
                    "If lock_timeout is set on the Spark connection, adjust it in the JDBC options.",
                ],
                patch_hint=PatchHint(
                    file="spark/jobs/jdbc_config.py",
                    changes=[
                        "# Add lock_timeout to the JDBC connection options to fail fast "
                        "rather than blocking indefinitely:",
                        '# .option("sessionInitStatement", "SET lock_timeout = \'30s\'")',
                    ],
                ),
            )
        ],
    )
    result.findings.append(finding)
    result.recommendations.extend(finding.recommendations)


def _classify_long_running_query(result: DBAnalysisResult) -> None:
    long_running = [
        q for q in result.diagnostics.active_queries
        if q.duration_seconds is not None and q.duration_seconds > 120
    ]
    if not long_running:
        return

    worst = max(long_running, key=lambda q: q.duration_seconds or 0)
    ev = _make_evidence(
        source="pg_stat_activity",
        signal="long_running_query_detected",
        severity="high",
        excerpt=(
            f"PID {worst.pid} running for {worst.duration_seconds:.0f}s. "
            f"State: {worst.state}. "
            f"Wait: {worst.wait_event_type}/{worst.wait_event}. "
            f"Query: {worst.query_excerpt or '(redacted)'}."
        ),
    )
    result.evidence.append(ev)

    finding = DBFinding(
        category="DB_QUERY_PERFORMANCE",
        severity="high",
        confidence=0.85,
        summary=(
            f"{len(long_running)} query/session(s) running longer than 120s. "
            "This may explain a stalled Spark JDBC stage."
        ),
        evidence=[ev],
        recommendations=[
            Recommendation(
                recommendation_id=f"db-longq-{ev.id[:8]}",
                type="DB",
                title="Investigate long-running PostgreSQL query blocking the Spark JDBC stage",
                reason=(
                    f"PID {worst.pid} has been running for {worst.duration_seconds:.0f}s "
                    f"(evidence: {ev.id}). Long queries hold resources and may serialize "
                    "Spark JDBC partition reads."
                ),
                risk="medium",
                pr_ready=True,
                validation_steps=[
                    "Run EXPLAIN (ANALYZE, BUFFERS) on the query to identify the slow node.",
                    "Check for sequential scans on large tables and add indexes if missing.",
                    "Re-run the Spark step after the long-running query completes or is "
                    "addressed and confirm JDBC stage duration drops.",
                ],
                rollback_steps=[
                    "Index additions are additive — dropping the index reverts the change.",
                    "Statistics refresh (ANALYZE) is safe and idempotent.",
                ],
                patch_hint=PatchHint(
                    file="sql/migrations/add_indexes.sql",
                    changes=[
                        "-- Run EXPLAIN (ANALYZE) first to identify missing indexes:",
                        "-- EXPLAIN (ANALYZE, BUFFERS) <query>;",
                        "-- Then create the index concurrently to avoid locking:",
                        "-- CREATE INDEX CONCURRENTLY idx_<table>_<col> ON <table>(<col>);",
                    ],
                ),
            )
        ],
    )
    result.findings.append(finding)
    result.recommendations.extend(finding.recommendations)


def _classify_jdbc_partition_hotspot(
    result: DBAnalysisResult,
    jdbc_table: str | None,
    log_evidence: list[EvidenceItem],
) -> None:
    # Signal 1: log evidence mentions JDBC with no partitioning
    jdbc_log_signal = any(
        "jdbc" in (item.signal or "").lower() and "partition" not in (item.excerpt or "").lower()
        for item in log_evidence
    )
    # Signal 2: the target table has very high seq_scan count and large row count
    high_seq_tables = [
        ts for ts in result.diagnostics.table_stats
        if (ts.seq_scans or 0) > 50 and (ts.row_estimate or 0) > 100_000
    ]
    hotspot_table: TableStats | None = None
    if jdbc_table:
        hotspot_table = next(
            (ts for ts in high_seq_tables if ts.table_name.lower() == jdbc_table.lower()),
            high_seq_tables[0] if high_seq_tables else None,
        )
    elif high_seq_tables:
        hotspot_table = high_seq_tables[0]

    if not jdbc_log_signal and hotspot_table is None:
        return

    table_ref = (hotspot_table.table_name if hotspot_table else jdbc_table) or "the target table"
    ev = _make_evidence(
        source="pg_stat_user_tables",
        signal="jdbc_partition_hotspot",
        severity="high",
        excerpt=(
            f"Table `{table_ref}` has "
            f"{hotspot_table.seq_scans or '?'} sequential scans and "
            f"~{hotspot_table.row_estimate or '?'} rows. "
            "Spark JDBC reads without `numPartitions`/`partitionColumn` will serialize all reads "
            "through a single executor."
            if hotspot_table else
            f"Log evidence indicates JDBC reads against `{table_ref}` with no partition hint."
        ),
    )
    result.evidence.append(ev)

    finding = DBFinding(
        category="DB_PARTITION_HOTSPOT",
        severity="high",
        confidence=0.8 if hotspot_table else 0.6,
        summary=(
            f"Spark JDBC reads from `{table_ref}` appear unpartitioned, causing a single-task "
            "bottleneck and sequential full-table scans."
        ),
        evidence=[ev],
        recommendations=[
            Recommendation(
                recommendation_id=f"db-jdbc-part-{ev.id[:8]}",
                type="DB",
                title=f"Add JDBC partition options for Spark reads from `{table_ref}`",
                reason=(
                    f"Unpartitioned JDBC reads from `{table_ref}` create a single-executor "
                    f"bottleneck (evidence: {ev.id}). Adding `numPartitions`, "
                    "`partitionColumn`, `lowerBound`, and `upperBound` allows parallel reads."
                ),
                risk="low",
                pr_ready=True,
                validation_steps=[
                    f"Confirm `{table_ref}` has a numeric or date column suitable for range partitioning.",
                    "Set `numPartitions` to the target parallelism (e.g., number of YARN vcores).",
                    "Re-run the Spark step and observe executor task counts increase.",
                    "Verify row counts match before and after the change.",
                ],
                rollback_steps=[
                    "Remove the partitioning options to revert to single-task reads.",
                    "If the partition column is not indexed, add `CREATE INDEX CONCURRENTLY` "
                    "to avoid full-table scans on each partition boundary check.",
                ],
                patch_hint=PatchHint(
                    file="spark/jobs/jdbc_reader.py",
                    changes=[
                        "# Replace single-partition JDBC read with partitioned read:",
                        f'# df = spark.read.format("jdbc") \\',
                        f'#     .option("url", jdbc_url) \\',
                        f'#     .option("dbtable", "{table_ref}") \\',
                        '#     .option("partitionColumn", "<numeric_column>") \\',
                        '#     .option("lowerBound", "<min_value>") \\',
                        '#     .option("upperBound", "<max_value>") \\',
                        '#     .option("numPartitions", "20") \\',
                        '#     .load()',
                    ],
                ),
            )
        ],
    )
    result.findings.append(finding)
    result.recommendations.extend(finding.recommendations)


def _classify_large_join_spill(result: DBAnalysisResult) -> None:
    spill_nodes = [n for n in result.diagnostics.explain_nodes if n.nested_loop]
    row_off_nodes = [n for n in result.diagnostics.explain_nodes if n.plan_rows_off]

    if not spill_nodes and not row_off_nodes:
        return

    desc_parts: list[str] = []
    if spill_nodes:
        desc_parts.append(f"{len(spill_nodes)} nested-loop join node(s) found in EXPLAIN output")
    if row_off_nodes:
        desc_parts.append(f"{len(row_off_nodes)} node(s) with row-estimate errors > 10x")

    ev = _make_evidence(
        source="pg_explain",
        signal="large_join_spill",
        severity="high",
        excerpt="; ".join(desc_parts) + ".",
    )
    result.evidence.append(ev)

    finding = DBFinding(
        category="DB_LARGE_JOIN_SPILL",
        severity="high",
        confidence=0.75,
        summary=(
            "EXPLAIN output shows nested-loop joins or severe row-estimate errors that "
            "indicate potential hash/sort spill and slow query execution."
        ),
        evidence=[ev],
        recommendations=[
            Recommendation(
                recommendation_id=f"db-join-spill-{ev.id[:8]}",
                type="DB",
                title="Improve join strategy and row estimates to reduce spill",
                reason=(
                    f"EXPLAIN analysis found join/estimate issues (evidence: {ev.id}). "
                    "Nested-loop joins on large tables spill to disk; stale statistics cause "
                    "the planner to choose bad plans."
                ),
                risk="low",
                pr_ready=True,
                validation_steps=[
                    "Run EXPLAIN (ANALYZE, BUFFERS) and confirm actual vs estimated rows.",
                    "Run ANALYZE on the affected tables to refresh statistics.",
                    "Re-run EXPLAIN after ANALYZE and confirm the planner switches to hash join.",
                    "Re-run the Spark JDBC step and measure query duration improvement.",
                ],
                rollback_steps=[
                    "ANALYZE is safe and non-destructive.",
                    "If enable_hashjoin was disabled, re-enable it: SET enable_hashjoin = on;",
                ],
                patch_hint=PatchHint(
                    file="sql/migrations/refresh_statistics.sql",
                    changes=[
                        "-- Refresh table statistics to fix planner row estimates:",
                        "-- ANALYZE <schema>.<table>;",
                        "-- Or for all tables in the schema:",
                        "-- ANALYZE;",
                        "-- To force hash join for a specific query (session-level):",
                        "-- SET enable_nestloop = off;",
                    ],
                ),
            )
        ],
    )
    result.findings.append(finding)
    result.recommendations.extend(finding.recommendations)


def _classify_query_performance(result: DBAnalysisResult) -> None:
    seq_scan_nodes = [n for n in result.diagnostics.explain_nodes if n.seq_scan]
    missing_idx_tables = [
        ts for ts in result.diagnostics.table_stats
        if (ts.seq_scans or 0) > 200 and (ts.index_scans or 0) == 0 and (ts.row_estimate or 0) > 10_000
    ]

    if not seq_scan_nodes and not missing_idx_tables:
        return

    desc_parts: list[str] = []
    if seq_scan_nodes:
        desc_parts.append(f"{len(seq_scan_nodes)} sequential scan node(s) in EXPLAIN output")
    if missing_idx_tables:
        names = ", ".join(f"`{t.table_name}`" for t in missing_idx_tables[:3])
        desc_parts.append(f"high seq-scan tables with no index usage: {names}")

    ev = _make_evidence(
        source="pg_stat_user_tables",
        signal="sequential_scan_detected",
        severity="medium",
        excerpt="; ".join(desc_parts) + ".",
    )
    result.evidence.append(ev)

    finding = DBFinding(
        category="DB_QUERY_PERFORMANCE",
        severity="medium",
        confidence=0.7,
        summary=(
            "Sequential scans on large tables detected. "
            "Adding indexes may significantly reduce Spark JDBC stage duration."
        ),
        evidence=[ev],
        recommendations=[
            Recommendation(
                recommendation_id=f"db-seqscan-{ev.id[:8]}",
                type="DB",
                title="Add missing indexes to eliminate sequential scans on large tables",
                reason=(
                    f"Sequential scans detected (evidence: {ev.id}). "
                    "Spark JDBC reads that filter on un-indexed columns cause full-table scans "
                    "that grow linearly with table size."
                ),
                risk="low",
                pr_ready=True,
                validation_steps=[
                    "Run EXPLAIN (ANALYZE) on the slow Spark JDBC query to identify scan nodes.",
                    "Create the index concurrently: CREATE INDEX CONCURRENTLY.",
                    "Re-run EXPLAIN and confirm the planner uses the index.",
                    "Re-run the Spark step and measure latency improvement.",
                ],
                rollback_steps=[
                    "Drop the index with DROP INDEX CONCURRENTLY if it does not improve performance.",
                    "Index creation is additive — it never changes existing data.",
                ],
                patch_hint=PatchHint(
                    file="sql/migrations/add_indexes.sql",
                    changes=[
                        "-- Create indexes on the filter/join columns used by the Spark JDBC query:",
                        "-- CREATE INDEX CONCURRENTLY idx_<table>_<col>",
                        "--     ON <schema>.<table> (<col>);",
                        "-- Rollback:",
                        "-- DROP INDEX CONCURRENTLY idx_<table>_<col>;",
                    ],
                ),
            )
        ],
    )
    result.findings.append(finding)
    result.recommendations.extend(finding.recommendations)


# ---------------------------------------------------------------------------
# Missing index detection
# ---------------------------------------------------------------------------

def _detect_missing_indexes(
    connection: DBConnection,
    result: DBAnalysisResult,
    jdbc_table: str | None,
) -> None:
    try:
        rows = connection.execute_query(_SQL_MISSING_INDEXES)
    except Exception as exc:
        result.warnings.append(DBWarning(code="QUERY_TIMEOUT", message=_safe_msg(exc), recoverable=True))
        return

    for row in rows:
        table_name = str(row.get("table_name", ""))
        result.diagnostics.table_stats.append(
            TableStats(
                schema_name=str(row.get("schema_name", "public")),
                table_name=table_name,
                row_estimate=_opt_int(row.get("row_estimate")),
                seq_scans=_opt_int(row.get("seq_scan")),
                index_scans=_opt_int(row.get("idx_scan")),
            )
        )

    # Emit a DB_MISSING_INDEX finding when the jdbc_table has no index usage
    if jdbc_table:
        match = next(
            (r for r in rows if str(r.get("table_name", "")).lower() == jdbc_table.lower()),
            None,
        )
        if match and (_opt_int(match.get("idx_scan")) or 0) == 0:
            ev = _make_evidence(
                source="pg_stat_user_tables",
                signal="missing_index",
                severity="high",
                excerpt=(
                    f"Table `{jdbc_table}` has {match.get('seq_scan')} sequential scans, "
                    f"0 index scans, ~{match.get('row_estimate')} rows."
                ),
            )
            result.evidence.append(ev)
            finding = DBFinding(
                category="DB_MISSING_INDEX",
                severity="high",
                confidence=0.85,
                summary=f"Table `{jdbc_table}` has no index usage and is being sequentially scanned.",
                evidence=[ev],
                recommendations=[
                    Recommendation(
                        recommendation_id=f"db-idx-{ev.id[:8]}",
                        type="DB",
                        title=f"Create index on `{jdbc_table}` to avoid sequential scans",
                        reason=(
                            f"`{jdbc_table}` has no index usage and {match.get('seq_scan')} "
                            f"sequential scans (evidence: {ev.id}). "
                            "Spark JDBC queries that filter or join on this table need an index."
                        ),
                        risk="low",
                        pr_ready=True,
                        validation_steps=[
                            f"Run EXPLAIN (ANALYZE) on the Spark JDBC query against `{jdbc_table}`.",
                            "Identify the filter/join column and create a CONCURRENTLY index.",
                            "Re-run EXPLAIN and confirm index usage.",
                        ],
                        rollback_steps=[
                            f"DROP INDEX CONCURRENTLY <index_name> to remove the index.",
                        ],
                        patch_hint=PatchHint(
                            file="sql/migrations/add_indexes.sql",
                            changes=[
                                f"-- Add index to {jdbc_table} (replace <col> with the actual column):",
                                f"CREATE INDEX CONCURRENTLY idx_{jdbc_table}_col",
                                f"    ON {jdbc_table} (<col>);",
                                "-- Rollback:",
                                f"-- DROP INDEX CONCURRENTLY idx_{jdbc_table}_col;",
                            ],
                        ),
                    )
                ],
            )
            result.findings.append(finding)
            result.recommendations.extend(finding.recommendations)


# ---------------------------------------------------------------------------
# EXPLAIN analysis
# ---------------------------------------------------------------------------

_SAFE_EXPLAIN_RE = re.compile(r"^\s*SELECT\b", re.IGNORECASE)


def _run_explain(connection: DBConnection, sql: str, result: DBAnalysisResult) -> None:
    if not _SAFE_EXPLAIN_RE.match(sql):
        result.warnings.append(
            DBWarning(
                code="PARSE_ERROR",
                message="EXPLAIN is only supported for SELECT statements.",
                recoverable=True,
            )
        )
        return

    explain_sql = f"EXPLAIN (FORMAT JSON, ANALYZE false) {sql}"
    try:
        rows = connection.execute_query(explain_sql)
    except Exception as exc:
        result.warnings.append(DBWarning(code="QUERY_TIMEOUT", message=_safe_msg(exc), recoverable=True))
        return

    if not rows:
        return

    try:
        plan_json = rows[0].get("QUERY PLAN") or rows[0].get("query plan") or rows[0].get("Query Plan")
        if isinstance(plan_json, str):
            plan_data = json.loads(plan_json)
        else:
            plan_data = plan_json

        if isinstance(plan_data, list) and plan_data:
            plan_data = plan_data[0]

        _parse_explain_nodes(plan_data.get("Plan", {}), result)
    except Exception as exc:
        result.warnings.append(DBWarning(code="PARSE_ERROR", message=_safe_msg(exc), recoverable=True))


def _parse_explain_nodes(node: dict, result: DBAnalysisResult) -> None:
    if not isinstance(node, dict):
        return

    node_type = str(node.get("Node Type", ""))
    plan_rows = _opt_int(node.get("Plan Rows"))
    actual_rows = _opt_int(node.get("Actual Rows"))
    actual_loops = _opt_int(node.get("Actual Loops"))
    total_cost = _opt_float(node.get("Total Cost"))

    plan_rows_off = (
        plan_rows is not None
        and actual_rows is not None
        and actual_rows > 0
        and plan_rows > 0
        and (actual_rows / plan_rows > 10 or plan_rows / actual_rows > 10)
    )
    is_seq_scan = "Seq Scan" in node_type
    is_nested_loop = "Nested Loop" in node_type

    result.diagnostics.explain_nodes.append(
        ExplainNode(
            node_type=node_type,
            rows_estimate=plan_rows,
            actual_rows=actual_rows,
            actual_loops=actual_loops,
            cost=total_cost,
            plan_rows_off=plan_rows_off,
            seq_scan=is_seq_scan,
            nested_loop=is_nested_loop,
        )
    )

    for child in node.get("Plans", []):
        _parse_explain_nodes(child, result)


# ---------------------------------------------------------------------------
# Connection failure finding
# ---------------------------------------------------------------------------

def _add_connection_failure_finding(result: DBAnalysisResult, error_text: str) -> None:
    ev = _make_evidence(
        source="db_connection",
        signal="connection_failure",
        severity="critical",
        excerpt=_safe_msg_short(error_text),
    )
    result.evidence.append(ev)

    finding = DBFinding(
        category="DB_CONNECTION_FAILURE",
        severity="critical",
        confidence=1.0,
        summary="Could not connect to the PostgreSQL database.",
        evidence=[ev],
        recommendations=[
            Recommendation(
                recommendation_id=f"db-conn-{ev.id[:8]}",
                type="DB",
                title="Restore database connectivity for the Spark JDBC stage",
                reason=(
                    f"The DB analyzer could not connect to the database (evidence: {ev.id}). "
                    "JDBC stages will fail or hang until connectivity is restored."
                ),
                risk="high",
                pr_ready=False,
                validation_steps=[
                    "Verify the DB host, port, and credentials in the Spark JDBC URL.",
                    "Check VPC security group rules to allow the EMR subnet to reach the DB port.",
                    "Test connectivity from the EMR primary node: "
                    "`psql -h <host> -p <port> -U <user> -c 'SELECT 1'`.",
                    "Check RDS/Aurora instance status in the AWS console.",
                ],
                rollback_steps=[
                    "Correct the JDBC URL or credentials in the EMR step config.",
                    "Update the security group inbound rule if the EMR subnet changed.",
                ],
            )
        ],
    )
    result.findings.append(finding)
    result.recommendations.extend(finding.recommendations)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_evidence(
    source: str,
    signal: str,
    severity: str = "medium",
    excerpt: str | None = None,
) -> EvidenceItem:
    return EvidenceItem(
        id=str(uuid.uuid4()),
        source=source,
        severity=severity,  # type: ignore[arg-type]
        signal=signal,
        excerpt=excerpt,
        redacted=True,
    )


_CREDENTIAL_RE = re.compile(
    r"(?i)(password|passwd|pwd|secret|token|key|credential)\s*[=:]\s*\S+",
    re.IGNORECASE,
)
_HOSTNAME_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def _redact_query(text: str) -> str:
    text = _CREDENTIAL_RE.sub(r"\1=[REDACTED]", text)
    return text


def _safe_msg(exc: Exception) -> str:
    msg = str(exc)
    msg = _CREDENTIAL_RE.sub("[REDACTED]", msg)
    return msg[:300]


def _safe_msg_short(text: str) -> str:
    text = _CREDENTIAL_RE.sub("[REDACTED]", text)
    return text[:200]


def _opt_str(v: Any) -> str | None:
    return str(v) if v is not None else None


def _opt_int(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _opt_float(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _opt_datetime(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v
    return None
