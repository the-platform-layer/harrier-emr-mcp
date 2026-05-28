"""Tests for the Slice 15 code analyzer."""

from __future__ import annotations

import pytest

from harrier_mcp.analyzers.code_analyzer import (
    DEPENDENCY_FILES,
    CodeAnalyzer,
    CodeWarning,
    FileReader,
    StackTraceRef,
    _dependency_present,
    _jdbc_has_partitioning,
    _looks_like_repo_file,
)
from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.investigation import RepoContext


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------

OWNER = "acme"
REPO = "spark-jobs"
BRANCH = "main"

DEFAULT_REPO = RepoContext(provider="github", owner=OWNER, name=REPO, branch=BRANCH)


def repo(branch: str = BRANCH) -> RepoContext:
    return RepoContext(provider="github", owner=OWNER, name=REPO, branch=branch)


def log_ev(signal: str, excerpt: str | None = None, source: str = "driver_logs") -> EvidenceItem:
    return EvidenceItem(
        id="ev-001",
        source=source,
        severity="high",
        signal=signal,
        excerpt=excerpt,
        redacted=True,
    )


class MockFileReader:
    """Configurable in-memory file reader — no HTTP calls."""

    def __init__(self, files: dict[str, str | None] | None = None) -> None:
        self._files: dict[str, str | None] = files or {}
        self.fetched: list[str] = []

    def get_file_content(self, owner: str, repo: str, path: str, ref: str = "main") -> str | None:
        self.fetched.append(path)
        return self._files.get(path)

    def file_url(self, owner: str, repo: str, path: str, ref: str, line: int | None = None) -> str:
        base = f"https://github.com/{owner}/{repo}/blob/{ref}/{path}"
        return f"{base}#L{line}" if line else base


class ErrorFileReader:
    """File reader that raises an exception on every call."""

    def get_file_content(self, owner: str, repo: str, path: str, ref: str = "main") -> str | None:
        raise RuntimeError(f"Simulated fetch error for {path}")

    def file_url(self, owner: str, repo: str, path: str, ref: str, line: int | None = None) -> str:
        return f"https://github.com/{owner}/{repo}/blob/{ref}/{path}"


def assert_is_file_reader(client: object) -> None:
    assert isinstance(client, FileReader), f"{type(client)} does not satisfy FileReader protocol"


# ---------------------------------------------------------------------------
# Protocol compliance
# ---------------------------------------------------------------------------

def test_mock_file_reader_satisfies_protocol():
    assert_is_file_reader(MockFileReader())


# ---------------------------------------------------------------------------
# No-client path
# ---------------------------------------------------------------------------

def test_no_client_returns_warning_and_empty_result():
    result = CodeAnalyzer(client=None).analyze(DEFAULT_REPO, [], [])

    assert len(result.evidence) == 0
    assert len(result.recommendations) == 0
    assert any(w.code == "NO_CLIENT" for w in result.warnings)


# ---------------------------------------------------------------------------
# File fetching
# ---------------------------------------------------------------------------

def test_missing_job_file_produces_not_found_warning():
    client = MockFileReader(files={})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["spark_jobs/etl.py"], [])

    assert any(w.code == "NOT_FOUND" and "etl.py" in w.message for w in result.warnings)
    assert "spark_jobs/etl.py" not in result.files_fetched


def test_found_job_file_is_recorded_in_files_fetched():
    client = MockFileReader(files={"spark_jobs/etl.py": "df = spark.read.csv('s3://bucket/raw')"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["spark_jobs/etl.py"], [])

    assert "spark_jobs/etl.py" in result.files_fetched


def test_fetch_error_produces_fetch_error_warning():
    result = CodeAnalyzer(client=ErrorFileReader()).analyze(DEFAULT_REPO, ["spark_jobs/etl.py"], [])

    assert any(w.code == "FETCH_ERROR" for w in result.warnings)


def test_no_job_files_produces_warning():
    client = MockFileReader(files={"requirements.txt": "pyspark==3.4.0\n"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [])

    assert any(w.code == "NO_JOB_FILES" for w in result.warnings)


def test_dependency_files_are_fetched_automatically():
    client = MockFileReader(
        files={
            "requirements.txt": "pyspark==3.4.0\n",
            "pyproject.toml": '[tool.poetry]\nname = "jobs"\n',
        }
    )
    CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [])

    for dep_file in DEPENDENCY_FILES:
        # Every dependency file in the list should have been attempted
        assert dep_file in client.fetched


# ---------------------------------------------------------------------------
# Code pattern detection
# ---------------------------------------------------------------------------

def test_collect_call_produces_evidence():
    code = "results = df.filter(df.id > 0).collect()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("collect()" in s for s in signals)


def test_to_pandas_call_produces_evidence():
    code = "pdf = df.select('id', 'value').toPandas()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("toPandas()" in s for s in signals)


def test_coalesce_to_few_partitions_produces_evidence():
    code = "df.coalesce(1).write.parquet('s3://bucket/out')\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("coalesce" in s for s in signals)


def test_repartition_to_few_partitions_produces_evidence():
    code = "df.repartition(2).write.parquet('s3://bucket/out')\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("repartition" in s for s in signals)


def test_broadcast_produces_evidence():
    code = "joined = df.join(broadcast(lookup), 'key')\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("broadcast" in s for s in signals)


def test_join_produces_evidence():
    code = "result = left.join(right, 'customer_id', 'left')\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("join" in s for s in signals)


def test_cache_produces_evidence():
    code = "df.cache()\ncount = df.count()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("persist" in s.lower() or "cache" in s.lower() for s in signals)


def test_jdbc_without_num_partitions_produces_evidence():
    code = (
        'df = spark.read.format("jdbc")\n'
        '    .option("url", "jdbc:postgresql://host/db")\n'
        '    .option("dbtable", "orders")\n'
        '    .load()\n'
    )
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    assert any("missing" in s.lower() or "JDBC" in s for s in signals)


def test_jdbc_with_num_partitions_does_not_flag_missing():
    code = (
        'df = spark.read.format("jdbc")\n'
        '    .option("url", "jdbc:postgresql://host/db")\n'
        '    .option("dbtable", "orders")\n'
        '    .option("numPartitions", "20")\n'
        '    .option("partitionColumn", "order_id")\n'
        '    .load()\n'
    )
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    signals = [ev.signal for ev in result.evidence if ev.source == "code"]
    # Should not flag numPartitions as missing
    assert not any("missing numPartitions" in s for s in signals)


def test_clean_code_produces_no_evidence():
    code = (
        "df = spark.read.parquet('s3://bucket/raw')\n"
        "agg = df.groupBy('country').count()\n"
        "agg.write.parquet('s3://bucket/out')\n"
    )
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    code_evidence = [ev for ev in result.evidence if ev.source == "code"]
    assert code_evidence == []


# ---------------------------------------------------------------------------
# Evidence fields
# ---------------------------------------------------------------------------

def test_code_evidence_has_source_uri():
    code = "results = df.collect()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    collect_ev = next(ev for ev in result.evidence if "collect" in ev.signal)
    assert collect_ev.source_uri is not None
    assert "github.com" in collect_ev.source_uri
    assert "etl.py" in collect_ev.source_uri


def test_code_evidence_has_bounded_excerpt():
    code = "results = df.collect()\n" * 50  # 50 lines to ensure bounding
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    for ev in result.evidence:
        if ev.excerpt:
            assert len(ev.excerpt) <= 320, "excerpt exceeds bound"


def test_code_evidence_is_redacted():
    code = (
        "password = 'supersecret123'\n"
        "results = df.collect()\n"
    )
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    for ev in result.evidence:
        assert ev.redacted is True
        if ev.excerpt:
            assert "supersecret123" not in ev.excerpt


def test_code_evidence_severity_is_valid():
    code = "pdf = df.toPandas()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    for ev in result.evidence:
        assert ev.severity in ("low", "medium", "high", "critical")


# ---------------------------------------------------------------------------
# Missing dependency detection
# ---------------------------------------------------------------------------

def test_missing_python_module_is_detected():
    log_ev_item = log_ev("ModuleNotFoundError: No module named 'my_custom_lib'")
    client = MockFileReader(files={"requirements.txt": "pyspark==3.4.0\n"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    assert "my_custom_lib" in result.missing_dependencies


def test_missing_module_present_in_requirements_is_not_flagged():
    log_ev_item = log_ev("ModuleNotFoundError: No module named 'boto3'")
    client = MockFileReader(files={"requirements.txt": "boto3==1.34.0\n"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    assert "boto3" not in result.missing_dependencies


def test_missing_module_in_pyproject_is_not_flagged():
    log_ev_item = log_ev("ModuleNotFoundError: No module named 'pandas'")
    client = MockFileReader(
        files={"pyproject.toml": '[tool.poetry.dependencies]\npandas = ">=1.5"\n'}
    )
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    assert "pandas" not in result.missing_dependencies


def test_missing_dependency_produces_code_evidence():
    log_ev_item = log_ev("ModuleNotFoundError: No module named 'absent_lib'")
    client = MockFileReader(files={"requirements.txt": "pyspark==3.4.0\n"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    assert any("absent_lib" in ev.signal for ev in result.evidence)


def test_no_log_evidence_produces_no_missing_deps():
    client = MockFileReader(files={"requirements.txt": "pyspark==3.4.0\n"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [])

    assert result.missing_dependencies == []


# ---------------------------------------------------------------------------
# Stack trace mapping
# ---------------------------------------------------------------------------

def test_python_stack_trace_is_extracted():
    trace = 'File "spark_jobs/etl.py", line 42, in process_data'
    log_ev_item = log_ev(trace)
    client = MockFileReader(files={"spark_jobs/etl.py": "x = 1\n" * 50})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    assert any(
        ref.file == "spark_jobs/etl.py" and ref.line_number == 42
        for ref in result.stack_trace_refs
    )


def test_python_stack_trace_includes_function_name():
    trace = 'File "spark_jobs/etl.py", line 17, in run_aggregation'
    log_ev_item = log_ev(trace)
    client = MockFileReader(files={"spark_jobs/etl.py": "def run_aggregation():\n    pass\n"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    ref = next(r for r in result.stack_trace_refs if r.file == "spark_jobs/etl.py")
    assert ref.function == "run_aggregation"


def test_jvm_stack_trace_is_extracted():
    trace = "at org.apache.spark.sql.Dataset.collect(Dataset.scala:3521)"
    log_ev_item = log_ev(trace)
    client = MockFileReader(files={})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    assert any(ref.file == "Dataset.scala" and ref.line_number == 3521 for ref in result.stack_trace_refs)


def test_stdlib_file_stack_trace_does_not_attempt_fetch():
    trace = 'File "/usr/lib/python3.10/subprocess.py", line 1234, in _execute_child'
    log_ev_item = log_ev(trace)
    client = MockFileReader(files={})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    # Should not attempt to fetch /usr/lib paths (no NOT_FOUND warning for it)
    fetch_warnings = [w for w in result.warnings if w.code == "NOT_FOUND" and "subprocess.py" in (w.file or "")]
    assert not fetch_warnings


def test_stack_trace_source_excerpt_is_fetched_for_repo_files():
    trace = 'File "spark_jobs/etl.py", line 3, in transform'
    source = "def transform():\n    df = spark.read.csv('s3://bucket/raw')\n    return df.collect()\n"
    log_ev_item = log_ev(trace)
    client = MockFileReader(files={"spark_jobs/etl.py": source})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    ref = next(r for r in result.stack_trace_refs if r.file == "spark_jobs/etl.py")
    assert ref.matched_source_excerpt is not None


def test_duplicate_stack_trace_refs_are_deduplicated():
    trace = 'File "spark_jobs/etl.py", line 10, in transform'
    log_ev_item = log_ev(f"{trace}\n{trace}\n{trace}")
    client = MockFileReader(files={"spark_jobs/etl.py": "pass\n" * 20})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    matching = [r for r in result.stack_trace_refs if r.file == "spark_jobs/etl.py" and r.line_number == 10]
    assert len(matching) == 1


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

def test_collect_produces_code_recommendation():
    code = "results = df.collect()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    assert any(rec.type == "CODE" for rec in result.recommendations)


def test_missing_dependency_produces_dependency_recommendation():
    log_ev_item = log_ev("ModuleNotFoundError: No module named 'absent_lib'")
    client = MockFileReader(files={"requirements.txt": "pyspark==3.4.0\n"})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [log_ev_item])

    assert any(rec.type == "DEPENDENCY" for rec in result.recommendations)


def test_recommendations_have_required_fields():
    code = "df.collect()\ndf.toPandas()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    for rec in result.recommendations:
        assert rec.type
        assert rec.title
        assert rec.risk in ("low", "medium", "high")
        assert isinstance(rec.pr_ready, bool)


def test_recommendations_are_deduplicated():
    code = "df.collect()\ndf2.collect()\ndf3.collect()\n"
    client = MockFileReader(files={"jobs/etl.py": code})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, ["jobs/etl.py"], [])

    titles = [rec.title for rec in result.recommendations]
    assert len(titles) == len(set(titles)), "duplicate recommendation titles found"


# ---------------------------------------------------------------------------
# Code analyzer never modifies repository
# ---------------------------------------------------------------------------

def test_code_analyzer_never_modifies_repository():
    """The FileReader protocol has only read methods; the analyzer does not call any write method."""
    class StrictReadOnlyReader:
        def get_file_content(self, owner: str, repo: str, path: str, ref: str = "main") -> str | None:
            return None

        def file_url(self, owner: str, repo: str, path: str, ref: str, line: int | None = None) -> str:
            return f"https://github.com/{owner}/{repo}/blob/{ref}/{path}"

        def put_file(self, *args, **kwargs):
            raise AssertionError("put_file must not be called by CodeAnalyzer")

        def create_branch(self, *args, **kwargs):
            raise AssertionError("create_branch must not be called by CodeAnalyzer")

        def create_pull_request(self, *args, **kwargs):
            raise AssertionError("create_pull_request must not be called by CodeAnalyzer")

    reader = StrictReadOnlyReader()
    result = CodeAnalyzer(client=reader).analyze(  # type: ignore[arg-type]
        DEFAULT_REPO,
        ["spark_jobs/etl.py"],
        [log_ev("ModuleNotFoundError: No module named 'absent_lib'")],
    )
    # If no AssertionError was raised, the analyzer never called a mutating method.
    assert result is not None


# ---------------------------------------------------------------------------
# Result metadata
# ---------------------------------------------------------------------------

def test_result_contains_repo_metadata():
    client = MockFileReader(files={})
    result = CodeAnalyzer(client=client).analyze(repo("feature-branch"), [], [])

    assert result.repo_owner == OWNER
    assert result.repo_name == REPO
    assert result.repo_ref == "feature-branch"


def test_empty_analysis_has_no_evidence_or_recommendations():
    client = MockFileReader(files={})
    result = CodeAnalyzer(client=client).analyze(DEFAULT_REPO, [], [])

    assert result.evidence == []
    assert result.recommendations == []
    assert result.missing_dependencies == []
    assert result.stack_trace_refs == []


# ---------------------------------------------------------------------------
# Internal helper unit tests
# ---------------------------------------------------------------------------

def test_jdbc_has_partitioning_true():
    lines = [
        'df = spark.read.format("jdbc")',
        '.option("url", "jdbc:postgresql://host/db")',
        '.option("numPartitions", "20")',
        '.load()',
    ]
    assert _jdbc_has_partitioning(lines, 0, 10) is True


def test_jdbc_has_partitioning_false():
    lines = [
        'df = spark.read.format("jdbc")',
        '.option("url", "jdbc:postgresql://host/db")',
        '.option("dbtable", "orders")',
        '.load()',
    ]
    assert _jdbc_has_partitioning(lines, 0, 10) is False


def test_dependency_present_in_requirements_txt():
    contents = {"requirements.txt": "boto3==1.34.0\npyspark==3.4.0\n"}
    assert _dependency_present("boto3", contents) is True
    assert _dependency_present("absent_lib", contents) is False


def test_looks_like_repo_file():
    assert _looks_like_repo_file("spark_jobs/etl.py") is True
    assert _looks_like_repo_file("/usr/lib/python3.10/subprocess.py") is False
    assert _looks_like_repo_file("/opt/conda/lib/python3.10/site-packages/pyspark/sql.py") is False
    assert _looks_like_repo_file("<frozen importlib._bootstrap>") is False
