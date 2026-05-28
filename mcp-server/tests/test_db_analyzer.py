"""Tests for harrier_mcp/analyzers/db_analyzer.py (Slice 17)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

import pytest

from harrier_mcp.analyzers.db_analyzer import (
    DBConfig,
    DBConnection,
    DBAnalysisResult,
    DBFinding,
    ExplainNode,
    TableStats,
    analyze_db,
    _redact_query,
    _safe_msg,
    _opt_str,
    _opt_int,
    _opt_float,
    _SAFE_EXPLAIN_RE,
)
from harrier_mcp.models.evidence import EvidenceItem


# ---------------------------------------------------------------------------
# Mock connection helpers
# ---------------------------------------------------------------------------

class MockDBConnection:
    """In-memory mock that satisfies the DBConnection protocol."""

    def __init__(self, responses: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self._responses = responses or {}
        self.queries_executed: list[str] = []

    def execute_query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        self.queries_executed.append(sql)
        for key, rows in self._responses.items():
            if key in sql:
                return rows
        return []

    def close(self) -> None:
        pass


class ErrorOnConnectMock:
    """Fails on the very first execute_query (simulates connection failure)."""

    def execute_query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        raise RuntimeError("Connection refused: [Errno 111]")

    def close(self) -> None:
        pass


class SelectiveErrorMock:
    """Returns OK for version query but raises for specific subsequent queries."""

    def __init__(self, fail_keyword: str, error_msg: str = "timeout") -> None:
        self._fail_keyword = fail_keyword
        self._error_msg = error_msg

    def execute_query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        if "version()" in sql:
            return [{"version": "PostgreSQL 14.5"}]
        if self._fail_keyword in sql:
            raise RuntimeError(self._error_msg)
        return []

    def close(self) -> None:
        pass


def _make_log_evidence(signal: str = "jdbc_no_partition", excerpt: str = "") -> EvidenceItem:
    from datetime import datetime
    return EvidenceItem(
        id="ev-log-001",
        source="s3_log_collector",
        signal=signal,
        excerpt=excerpt,
        severity="medium",
    )


# ---------------------------------------------------------------------------
# Protocol compliance
# ---------------------------------------------------------------------------

class TestDBConnectionProtocol:
    def test_mock_satisfies_protocol(self):
        assert isinstance(MockDBConnection(), DBConnection)

    def test_error_mock_satisfies_protocol(self):
        assert isinstance(ErrorOnConnectMock(), DBConnection)


# ---------------------------------------------------------------------------
# DBConfig model
# ---------------------------------------------------------------------------

class TestDBConfig:
    def test_defaults(self):
        cfg = DBConfig(host="localhost", database="mydb", user="spark")
        assert cfg.port == 5432
        assert cfg.connect_timeout_seconds == 5
        assert cfg.statement_timeout_ms == 10_000

    def test_password_not_in_repr(self):
        cfg = DBConfig(host="db.example.com", database="prod", user="emr", password="secret123")
        assert "secret123" not in repr(cfg)


# ---------------------------------------------------------------------------
# Connection failure
# ---------------------------------------------------------------------------

class TestConnectionFailure:
    def test_connection_failure_returns_result(self):
        result = analyze_db(ErrorOnConnectMock())
        assert not result.diagnostics.connected

    def test_connection_failure_produces_warning(self):
        result = analyze_db(ErrorOnConnectMock())
        codes = [w.code for w in result.warnings]
        assert "CONNECTION_FAILURE" in codes

    def test_connection_failure_produces_finding(self):
        result = analyze_db(ErrorOnConnectMock())
        categories = [f.category for f in result.findings]
        assert "DB_CONNECTION_FAILURE" in categories

    def test_connection_failure_produces_recommendation(self):
        result = analyze_db(ErrorOnConnectMock())
        assert len(result.recommendations) >= 1

    def test_connection_failure_recommendation_type_is_db(self):
        result = analyze_db(ErrorOnConnectMock())
        types = {r.type for r in result.recommendations}
        assert "DB" in types

    def test_connection_failure_finding_confidence_is_1(self):
        result = analyze_db(ErrorOnConnectMock())
        cf_findings = [f for f in result.findings if f.category == "DB_CONNECTION_FAILURE"]
        assert cf_findings[0].confidence == 1.0

    def test_connection_failure_no_password_in_warning(self):
        class PwdErrorMock:
            def execute_query(self, sql, params=()):
                raise RuntimeError("password=SuperSecret123 authentication failed")
            def close(self): pass

        result = analyze_db(PwdErrorMock())
        for w in result.warnings:
            assert "SuperSecret123" not in w.message


# ---------------------------------------------------------------------------
# Successful connection / server version
# ---------------------------------------------------------------------------

class TestSuccessfulConnection:
    def _conn(self, extra: dict | None = None):
        responses = {"version()": [{"version": "PostgreSQL 14.5 on x86_64"}]}
        if extra:
            responses.update(extra)
        return MockDBConnection(responses)

    def test_connected_flag_is_true(self):
        result = analyze_db(self._conn())
        assert result.diagnostics.connected

    def test_server_version_stored(self):
        result = analyze_db(self._conn())
        assert "PostgreSQL 14.5" in (result.diagnostics.server_version or "")

    def test_no_findings_for_clean_db(self):
        result = analyze_db(self._conn())
        assert result.findings == []

    def test_no_warnings_for_clean_db(self):
        result = analyze_db(self._conn())
        assert result.warnings == []


# ---------------------------------------------------------------------------
# Lock contention → DB_LOCK_TIMEOUT
# ---------------------------------------------------------------------------

class TestLockTimeout:
    def _conn_with_lock(self):
        return MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_locks": [
                {
                    "pid": 1001,
                    "relation": "orders",
                    "lock_type": "relation",
                    "granted": False,
                    "blocking_pid": 1000,
                }
            ],
        })

    def test_lock_produces_db_lock_timeout_finding(self):
        result = analyze_db(self._conn_with_lock())
        categories = [f.category for f in result.findings]
        assert "DB_LOCK_TIMEOUT" in categories

    def test_lock_finding_severity_is_high(self):
        result = analyze_db(self._conn_with_lock())
        f = next(f for f in result.findings if f.category == "DB_LOCK_TIMEOUT")
        assert f.severity == "high"

    def test_lock_finding_has_evidence(self):
        result = analyze_db(self._conn_with_lock())
        f = next(f for f in result.findings if f.category == "DB_LOCK_TIMEOUT")
        assert len(f.evidence) >= 1

    def test_lock_recommendation_type_is_db(self):
        result = analyze_db(self._conn_with_lock())
        recs = [r for r in result.recommendations if "lock" in r.recommendation_id]
        assert recs[0].type == "DB"

    def test_lock_recommendation_has_validation_steps(self):
        result = analyze_db(self._conn_with_lock())
        recs = [r for r in result.recommendations if "lock" in r.recommendation_id]
        assert len(recs[0].validation_steps) >= 1

    def test_lock_recommendation_has_rollback_steps(self):
        result = analyze_db(self._conn_with_lock())
        recs = [r for r in result.recommendations if "lock" in r.recommendation_id]
        assert len(recs[0].rollback_steps) >= 1

    def test_no_lock_no_finding(self):
        conn = MockDBConnection({"version()": [{"version": "PostgreSQL 14"}]})
        result = analyze_db(conn)
        assert "DB_LOCK_TIMEOUT" not in [f.category for f in result.findings]


# ---------------------------------------------------------------------------
# Long-running query → DB_QUERY_PERFORMANCE
# ---------------------------------------------------------------------------

class TestLongRunningQuery:
    def _conn_with_long_query(self, duration: float = 300.0):
        return MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_stat_activity": [
                {
                    "pid": 2001,
                    "state": "active",
                    "wait_event_type": "Lock",
                    "wait_event": "relation",
                    "duration_seconds": duration,
                    "query_excerpt": "SELECT * FROM large_table WHERE id > 0",
                    "application_name": "harrier-emr",
                }
            ],
        })

    def test_long_query_produces_query_performance_finding(self):
        result = analyze_db(self._conn_with_long_query())
        categories = [f.category for f in result.findings]
        assert "DB_QUERY_PERFORMANCE" in categories

    def test_short_query_no_finding(self):
        result = analyze_db(self._conn_with_long_query(duration=30.0))
        # 30s < 120s threshold
        assert "DB_QUERY_PERFORMANCE" not in [f.category for f in result.findings]

    def test_long_query_evidence_contains_pid(self):
        result = analyze_db(self._conn_with_long_query())
        ev = next(e for e in result.evidence if "long_running" in e.signal)
        assert "2001" in (ev.excerpt or "")

    def test_long_query_evidence_is_redacted(self):
        conn = MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_stat_activity": [
                {
                    "pid": 2001,
                    "state": "active",
                    "wait_event_type": None,
                    "wait_event": None,
                    "duration_seconds": 200.0,
                    "query_excerpt": "SELECT * FROM t WHERE password='abc123'",
                    "application_name": None,
                }
            ],
        })
        result = analyze_db(conn)
        ev = next(e for e in result.evidence if "long_running" in e.signal)
        assert ev.redacted is True

    def test_long_query_patch_hint_present(self):
        result = analyze_db(self._conn_with_long_query())
        recs = [r for r in result.recommendations if "longq" in r.recommendation_id]
        assert recs[0].patch_hint is not None


# ---------------------------------------------------------------------------
# JDBC partition hotspot → DB_PARTITION_HOTSPOT
# ---------------------------------------------------------------------------

class TestJDBCPartitionHotspot:
    def _conn_with_hotspot_table(self, table: str = "orders"):
        return MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_stat_user_tables": [
                {
                    "schema_name": "public",
                    "table_name": table,
                    "row_estimate": 500_000,
                    "seq_scan": 120,
                    "index_scans": 0,
                    "dead_tuples": 1000,
                    "last_analyze": None,
                    "seq_tup_read": 60_000_000,
                    "idx_scan": 0,
                    "n_live_tup": 500_000,
                }
            ],
        })

    def test_hotspot_table_produces_partition_hotspot_finding(self):
        result = analyze_db(self._conn_with_hotspot_table(), jdbc_table="orders")
        categories = [f.category for f in result.findings]
        assert "DB_PARTITION_HOTSPOT" in categories

    def test_hotspot_recommendation_is_pr_ready(self):
        result = analyze_db(self._conn_with_hotspot_table(), jdbc_table="orders")
        recs = [r for r in result.recommendations if "jdbc-part" in r.recommendation_id]
        assert recs[0].pr_ready is True

    def test_hotspot_patch_hint_mentions_num_partitions(self):
        result = analyze_db(self._conn_with_hotspot_table(), jdbc_table="orders")
        recs = [r for r in result.recommendations if "jdbc-part" in r.recommendation_id]
        patch_text = "\n".join(recs[0].patch_hint.changes)
        assert "numPartitions" in patch_text

    def test_hotspot_patch_hint_mentions_table(self):
        result = analyze_db(self._conn_with_hotspot_table(), jdbc_table="orders")
        recs = [r for r in result.recommendations if "jdbc-part" in r.recommendation_id]
        patch_text = "\n".join(recs[0].patch_hint.changes)
        assert "orders" in patch_text

    def test_log_evidence_triggers_hotspot_finding(self):
        conn = MockDBConnection({"version()": [{"version": "PostgreSQL 14"}]})
        log_ev = _make_log_evidence(signal="jdbc_no_partition")
        result = analyze_db(conn, jdbc_table="orders", log_evidence=[log_ev])
        categories = [f.category for f in result.findings]
        assert "DB_PARTITION_HOTSPOT" in categories

    def test_no_hotspot_when_table_small(self):
        conn = MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_stat_user_tables": [
                {
                    "schema_name": "public",
                    "table_name": "tiny",
                    "row_estimate": 500,
                    "seq_scan": 5,
                    "index_scans": 0,
                    "dead_tuples": 0,
                    "last_analyze": None,
                    "seq_tup_read": 500,
                    "idx_scan": 0,
                    "n_live_tup": 500,
                }
            ],
        })
        result = analyze_db(conn, jdbc_table="tiny")
        assert "DB_PARTITION_HOTSPOT" not in [f.category for f in result.findings]


# ---------------------------------------------------------------------------
# Missing index → DB_MISSING_INDEX
# ---------------------------------------------------------------------------

class TestMissingIndex:
    def _conn_with_missing_index(self, table: str = "events"):
        return MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_stat_user_tables": [
                {
                    "schema_name": "public",
                    "table_name": table,
                    "seq_scan": 500,
                    "idx_scan": 0,
                    "row_estimate": 200_000,
                    "n_live_tup": 200_000,
                    "seq_tup_read": 100_000_000,
                }
            ],
        })

    def test_missing_index_finding_produced(self):
        result = analyze_db(self._conn_with_missing_index(), jdbc_table="events")
        categories = [f.category for f in result.findings]
        assert "DB_MISSING_INDEX" in categories

    def test_missing_index_finding_severity_is_high(self):
        result = analyze_db(self._conn_with_missing_index(), jdbc_table="events")
        f = next(f for f in result.findings if f.category == "DB_MISSING_INDEX")
        assert f.severity == "high"

    def test_missing_index_patch_hint_has_create_index(self):
        result = analyze_db(self._conn_with_missing_index(), jdbc_table="events")
        recs = [r for r in result.recommendations if "db-idx" in r.recommendation_id]
        patch_text = "\n".join(recs[0].patch_hint.changes)
        assert "CREATE INDEX CONCURRENTLY" in patch_text

    def test_missing_index_patch_hint_has_rollback(self):
        result = analyze_db(self._conn_with_missing_index(), jdbc_table="events")
        recs = [r for r in result.recommendations if "db-idx" in r.recommendation_id]
        patch_text = "\n".join(recs[0].patch_hint.changes)
        assert "DROP INDEX" in patch_text

    def test_no_missing_index_when_jdbc_table_not_specified(self):
        result = analyze_db(self._conn_with_missing_index())
        assert "DB_MISSING_INDEX" not in [f.category for f in result.findings]


# ---------------------------------------------------------------------------
# EXPLAIN analysis
# ---------------------------------------------------------------------------

class TestExplainAnalysis:
    def _explain_response(self, plan: dict) -> list[dict]:
        import json
        return [{"QUERY PLAN": json.dumps([{"Plan": plan}])}]

    def _conn_with_explain(self, plan: dict):
        return MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "EXPLAIN": self._explain_response(plan),
        })

    def test_explain_rejected_for_non_select(self):
        conn = MockDBConnection({"version()": [{"version": "PostgreSQL 14"}]})
        result = analyze_db(conn, explain_sql="DELETE FROM foo WHERE id=1")
        codes = [w.code for w in result.warnings]
        assert "PARSE_ERROR" in codes

    def test_explain_rejected_for_update(self):
        conn = MockDBConnection({"version()": [{"version": "PostgreSQL 14"}]})
        result = analyze_db(conn, explain_sql="UPDATE foo SET x=1")
        codes = [w.code for w in result.warnings]
        assert "PARSE_ERROR" in codes

    def test_explain_accepted_for_select(self):
        plan = {"Node Type": "Seq Scan", "Relation Name": "orders", "Plan Rows": 100, "Total Cost": 5.0}
        result = analyze_db(self._conn_with_explain(plan), explain_sql="SELECT * FROM orders")
        assert any(n.seq_scan for n in result.diagnostics.explain_nodes)

    def test_seq_scan_node_parsed(self):
        plan = {"Node Type": "Seq Scan", "Relation Name": "large_table", "Plan Rows": 10, "Total Cost": 9999.0}
        result = analyze_db(self._conn_with_explain(plan), explain_sql="SELECT * FROM large_table")
        seq_nodes = [n for n in result.diagnostics.explain_nodes if n.seq_scan]
        assert len(seq_nodes) == 1

    def test_nested_loop_node_detected(self):
        plan = {
            "Node Type": "Nested Loop",
            "Plan Rows": 1000,
            "Total Cost": 50000.0,
            "Plans": [],
        }
        result = analyze_db(self._conn_with_explain(plan), explain_sql="SELECT * FROM a JOIN b ON a.id=b.id")
        nl_nodes = [n for n in result.diagnostics.explain_nodes if n.nested_loop]
        assert len(nl_nodes) == 1

    def test_nested_loop_produces_large_join_spill_finding(self):
        plan = {"Node Type": "Nested Loop", "Plan Rows": 100000, "Total Cost": 99999.0, "Plans": []}
        result = analyze_db(self._conn_with_explain(plan), explain_sql="SELECT * FROM a JOIN b ON a.id=b.id")
        categories = [f.category for f in result.findings]
        assert "DB_LARGE_JOIN_SPILL" in categories

    def test_plan_rows_off_detected(self):
        plan = {
            "Node Type": "Hash Join",
            "Plan Rows": 1,
            "Actual Rows": 1_000_000,
            "Actual Loops": 1,
            "Total Cost": 1000.0,
            "Plans": [],
        }
        result = analyze_db(self._conn_with_explain(plan), explain_sql="SELECT * FROM x JOIN y ON x.id=y.id")
        off_nodes = [n for n in result.diagnostics.explain_nodes if n.plan_rows_off]
        assert len(off_nodes) == 1

    def test_child_plan_nodes_parsed(self):
        plan = {
            "Node Type": "Hash Join",
            "Plan Rows": 100,
            "Total Cost": 200.0,
            "Plans": [
                {"Node Type": "Seq Scan", "Plan Rows": 50, "Total Cost": 10.0, "Plans": []},
                {"Node Type": "Hash", "Plan Rows": 50, "Total Cost": 10.0, "Plans": []},
            ],
        }
        result = analyze_db(self._conn_with_explain(plan), explain_sql="SELECT * FROM a JOIN b ON a.id=b.id")
        assert len(result.diagnostics.explain_nodes) == 3


# ---------------------------------------------------------------------------
# No mutation invariants
# ---------------------------------------------------------------------------

class TestNoMutation:
    # Use regex patterns so 'GRANT' as a column name (e.g. blocking_lock.granted) is not flagged.
    _FORBIDDEN_PATTERNS = [
        re.compile(r"\bINSERT\b"),
        re.compile(r"\bUPDATE\b"),
        re.compile(r"\bDELETE\b"),
        re.compile(r"\bDROP\b"),
        re.compile(r"\bCREATE\s+TABLE\b"),
        re.compile(r"\bALTER\s+TABLE\b"),
        re.compile(r"\bTRUNCATE\b"),
        re.compile(r"\bGRANT\s+\w"),     # GRANT followed by privileges (not "granted" column)
        re.compile(r"\bREVOKE\s+\w"),    # REVOKE followed by privileges
        re.compile(r"\bpg_terminate_backend\b"),
        re.compile(r"\bpg_cancel_backend\b"),
        re.compile(r"\bVACUUM\b"),
        re.compile(r"\bCHECKPOINT\b"),
    ]

    def test_no_mutating_sql_executed(self):
        conn = MockDBConnection({"version()": [{"version": "PostgreSQL 14"}]})
        analyze_db(conn)
        for sql in conn.queries_executed:
            upper = sql.upper()
            for pattern in self._FORBIDDEN_PATTERNS:
                assert not pattern.search(upper), (
                    f"Forbidden SQL pattern '{pattern.pattern}' found in: {sql[:100]}"
                )

    def test_recommendations_do_not_apply_changes_directly(self):
        conn = MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_locks": [{"pid": 1, "relation": "t", "lock_type": "relation", "granted": False, "blocking_pid": 2}],
        })
        result = analyze_db(conn)
        for rec in result.recommendations:
            assert rec.pr_ready is not True or rec.patch_hint is not None or rec.validation_steps

    def test_no_credential_material_in_evidence(self):
        class PwdConn:
            def execute_query(self, sql, params=()):
                if "version()" in sql:
                    return [{"version": "PostgreSQL 14 password=abc123"}]
                return []
            def close(self): pass

        result = analyze_db(PwdConn())
        for ev in result.evidence:
            assert "abc123" not in (ev.excerpt or "")

    def test_patch_hints_contain_no_execute_statements(self):
        conn = MockDBConnection({
            "version()": [{"version": "PostgreSQL 14"}],
            "pg_locks": [{"pid": 1, "relation": "t", "lock_type": "relation", "granted": False, "blocking_pid": 2}],
        })
        result = analyze_db(conn)
        for rec in result.recommendations:
            if rec.patch_hint:
                for line in rec.patch_hint.changes:
                    upper = line.upper().strip()
                    assert not upper.startswith("EXECUTE "), f"EXECUTE found in patch hint: {line}"


# ---------------------------------------------------------------------------
# Partial failure / resilience
# ---------------------------------------------------------------------------

class TestPartialFailure:
    def test_stat_activity_timeout_returns_warning_not_crash(self):
        conn = SelectiveErrorMock(fail_keyword="pg_stat_activity")
        result = analyze_db(conn)
        assert result.diagnostics.connected
        codes = [w.code for w in result.warnings]
        assert "QUERY_TIMEOUT" in codes

    def test_pg_locks_error_returns_warning_not_crash(self):
        conn = SelectiveErrorMock(fail_keyword="pg_locks")
        result = analyze_db(conn)
        assert result.diagnostics.connected

    def test_explain_timeout_returns_warning_not_crash(self):
        conn = SelectiveErrorMock(fail_keyword="EXPLAIN")
        result = analyze_db(conn, explain_sql="SELECT * FROM orders")
        assert result.diagnostics.connected
        codes = [w.code for w in result.warnings]
        assert "QUERY_TIMEOUT" in codes


# ---------------------------------------------------------------------------
# Safety regex
# ---------------------------------------------------------------------------

class TestSafeExplainRe:
    def test_select_matches(self):
        assert _SAFE_EXPLAIN_RE.match("SELECT * FROM foo")

    def test_select_with_leading_space(self):
        assert _SAFE_EXPLAIN_RE.match("  SELECT id FROM foo")

    def test_delete_does_not_match(self):
        assert not _SAFE_EXPLAIN_RE.match("DELETE FROM foo")

    def test_update_does_not_match(self):
        assert not _SAFE_EXPLAIN_RE.match("UPDATE foo SET x=1")

    def test_insert_does_not_match(self):
        assert not _SAFE_EXPLAIN_RE.match("INSERT INTO foo VALUES (1)")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class TestHelpers:
    def test_redact_query_removes_password(self):
        q = "SELECT * FROM t WHERE password=mysecret"
        assert "mysecret" not in _redact_query(q)

    def test_redact_query_removes_token(self):
        q = "SET token=Bearer_abc123"
        result = _redact_query(q)
        assert "Bearer_abc123" not in result

    def test_safe_msg_truncates(self):
        msg = "x" * 1000
        assert len(_safe_msg(Exception(msg))) <= 300

    def test_opt_int_none(self):
        assert _opt_int(None) is None

    def test_opt_int_value(self):
        assert _opt_int("42") == 42

    def test_opt_float_none(self):
        assert _opt_float(None) is None

    def test_opt_float_value(self):
        assert abs((_opt_float("3.14") or 0) - 3.14) < 0.001

    def test_opt_str_none(self):
        assert _opt_str(None) is None

    def test_opt_str_value(self):
        assert _opt_str(42) == "42"

    def test_analyze_db_returns_db_analysis_result(self):
        conn = MockDBConnection({"version()": [{"version": "PostgreSQL 14"}]})
        result = analyze_db(conn)
        assert isinstance(result, DBAnalysisResult)
