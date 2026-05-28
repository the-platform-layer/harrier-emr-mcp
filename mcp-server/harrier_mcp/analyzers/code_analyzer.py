"""Code analyzer for Harrier EMR investigations.

Fetches Spark job source files and dependency manifests from a GitHub repository,
scans them for patterns that explain EMR/Spark failures, maps stack trace
file/line references to source code, and identifies missing dependencies.

This analyzer is strictly read-only — it never writes to or modifies any file.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem, EvidenceSeverity
from harrier_mcp.models.investigation import RepoContext
from harrier_mcp.models.recommendation import PatchHint, Recommendation
from harrier_mcp.safety.redaction import redact


# ---------------------------------------------------------------------------
# FileReader protocol — satisfied by RestGitHubClient via duck typing
# ---------------------------------------------------------------------------

@runtime_checkable
class FileReader(Protocol):
    """Minimal read-only GitHub interface required by CodeAnalyzer."""

    def get_file_content(self, owner: str, repo: str, path: str, ref: str = "main") -> str | None:
        """Return decoded file content, or None if the path does not exist."""
        ...

    def file_url(self, owner: str, repo: str, path: str, ref: str, line: int | None = None) -> str:
        """Return a human-readable GitHub blob URL."""
        ...


# ---------------------------------------------------------------------------
# Result models
# ---------------------------------------------------------------------------

CodeWarningCode = Literal[
    "NOT_FOUND",
    "PERMISSION_DENIED",
    "RATE_LIMITED",
    "FETCH_ERROR",
    "NO_CLIENT",
    "NO_JOB_FILES",
]


class CodeWarning(BaseModel):
    code: CodeWarningCode
    message: str
    file: str | None = None
    recoverable: bool = True


class StackTraceRef(BaseModel):
    file: str
    line_number: int | None = None
    function: str | None = None
    matched_source_excerpt: str | None = None


class CodeAnalysisResult(BaseModel):
    repo_owner: str
    repo_name: str
    repo_ref: str
    files_fetched: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    stack_trace_refs: list[StackTraceRef] = Field(default_factory=list)
    missing_dependencies: list[str] = Field(default_factory=list)
    warnings: list[CodeWarning] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Code patterns
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CodePattern:
    name: str
    regex: re.Pattern[str]
    signal: str
    severity: EvidenceSeverity
    recommendation_type: str
    recommendation_title: str
    risk: Literal["low", "medium", "high"]


CODE_PATTERNS: tuple[CodePattern, ...] = (
    CodePattern(
        name="collect_call",
        regex=re.compile(r"\.collect\(\)"),
        signal="collect() materialises the entire dataset to the driver heap.",
        severity="high",
        recommendation_type="CODE",
        recommendation_title="Replace .collect() with a distributed write or sample-based inspection",
        risk="medium",
    ),
    CodePattern(
        name="to_pandas_call",
        regex=re.compile(r"\.toPandas\(\)"),
        signal="toPandas() transfers the full DataFrame to the driver, causing driver OOM on large inputs.",
        severity="high",
        recommendation_type="CODE",
        recommendation_title="Replace .toPandas() with Pandas-on-Spark or a bounded sample",
        risk="medium",
    ),
    CodePattern(
        name="coalesce_low",
        regex=re.compile(r"\.coalesce\(\s*[1-3]\s*\)"),
        signal="coalesce() to 1-3 partitions serialises work onto very few executors.",
        severity="medium",
        recommendation_type="SPARK_CONFIG",
        recommendation_title="Replace low coalesce() with repartition() or AQE coalesce to avoid serialising work",
        risk="low",
    ),
    CodePattern(
        name="broadcast_explicit",
        regex=re.compile(r"(?<!\w)broadcast\s*\("),
        signal="broadcast() detected — verify broadcast variable size fits executor memory.",
        severity="medium",
        recommendation_type="CODE",
        recommendation_title="Verify broadcast variable fits in spark.driver.memory and executor memory overhead",
        risk="low",
    ),
    CodePattern(
        name="repartition_low",
        regex=re.compile(r"\.repartition\(\s*[1-9]\s*\)"),
        signal="repartition() to fewer than 10 partitions may create oversized partitions for large inputs.",
        severity="medium",
        recommendation_type="SPARK_CONFIG",
        recommendation_title="Increase repartition() count to match data volume and executor count",
        risk="low",
    ),
    CodePattern(
        name="join_without_hint",
        regex=re.compile(r"\.join\s*\("),
        signal="join() detected — check whether a broadcast hint or AQE skew join can optimise this.",
        severity="low",
        recommendation_type="CODE",
        recommendation_title="Review join strategy: add broadcast hint for small tables or enable AQE skew join",
        risk="low",
    ),
    CodePattern(
        name="jdbc_without_partitioning",
        regex=re.compile(r'(?i)(\.jdbc\s*\(|format\s*\(\s*["\']jdbc["\'])'),
        signal="JDBC source or sink detected — verify numPartitions, partitionColumn, lowerBound, and upperBound are set.",
        severity="medium",
        recommendation_type="SPARK_CONFIG",
        recommendation_title="Add numPartitions, partitionColumn, lowerBound, and upperBound to the JDBC options",
        risk="low",
    ),
    CodePattern(
        name="cache_or_persist",
        regex=re.compile(r"\.(persist|cache)\s*\("),
        signal="persist()/cache() detected — ensure the dataset fits in executor memory without causing OOM.",
        severity="low",
        recommendation_type="CODE",
        recommendation_title="Verify persisted dataset size is within executor memory limits",
        risk="low",
    ),
)

# Dependency manifest file paths (relative to repo root, in preference order)
DEPENDENCY_FILES = [
    "requirements.txt",
    "pyproject.toml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
]

# Python stack trace: File "path/to/file.py", line 42, in func_name
_PYTHON_TRACE_RE = re.compile(
    r'File\s+"([^"]+\.py)",\s+line\s+(\d+)(?:,\s+in\s+(\w+))?'
)
# Java/Scala stack trace: at com.example.Class.method(FileName.java:42)
_JVM_TRACE_RE = re.compile(
    r"at\s+[\w.$]+\.([\w$]+)\(([\w$.]+\.(?:java|scala|kt)):(\d+)\)"
)
# Module not found: ModuleNotFoundError: No module named 'my_lib'
_MISSING_MODULE_RE = re.compile(
    r"(?:ModuleNotFoundError|ImportError):\s*No module named\s+['\"]?([\w._-]+)['\"]?"
)
# ClassNotFoundException: com.example.MissingClass
_MISSING_CLASS_RE = re.compile(
    r"(?:ClassNotFoundException|ClassNotFoundError):\s*([\w.$]+)"
)

# Maximum chars to include in a code excerpt
_MAX_EXCERPT_CHARS = 300
# Context lines around a match for JDBC window scan
_JDBC_CONTEXT_LINES = 20


# ---------------------------------------------------------------------------
# Main analyzer class
# ---------------------------------------------------------------------------

class CodeAnalyzer:
    """Read-only Spark code analyzer that uses a GitHub file reader."""

    def __init__(self, client: FileReader | None = None) -> None:
        self._client = client

    def analyze(
        self,
        repo: RepoContext,
        job_files: list[str],
        log_evidence: list[EvidenceItem],
    ) -> CodeAnalysisResult:
        """Run all code analysis phases and return a CodeAnalysisResult.

        Never modifies the repository — all GitHub calls are read-only.
        """
        result = CodeAnalysisResult(
            repo_owner=repo.owner,
            repo_name=repo.name,
            repo_ref=repo.branch,
        )

        if self._client is None:
            result.warnings.append(
                CodeWarning(
                    code="NO_CLIENT",
                    message="No GitHub client configured; code analysis was skipped.",
                    recoverable=True,
                )
            )
            return result

        if not job_files:
            result.warnings.append(
                CodeWarning(
                    code="NO_JOB_FILES",
                    message="No Spark job files were specified; only dependency files will be scanned.",
                    recoverable=True,
                )
            )

        # --- Phase 1: scan job source files for code patterns ---
        for path in job_files:
            content = self._fetch(repo, path, result)
            if content is None:
                continue
            self._scan_code_patterns(repo, path, content, result)

        # --- Phase 2: fetch and inspect dependency manifests ---
        dep_contents: dict[str, str] = {}
        for dep_file in DEPENDENCY_FILES:
            content = self._fetch(repo, dep_file, result)
            if content is not None:
                dep_contents[dep_file] = content

        # --- Phase 3: detect missing dependencies from log evidence ---
        self._detect_missing_dependencies(log_evidence, dep_contents, result)

        # --- Phase 4: map stack trace file/line refs ---
        self._map_stack_traces(repo, log_evidence, result)

        # --- Phase 5: synthesise recommendations ---
        self._build_recommendations(result)

        return result

    # ---------------------------------------------------------------------------
    # Private helpers
    # ---------------------------------------------------------------------------

    def _fetch(
        self,
        repo: RepoContext,
        path: str,
        result: CodeAnalysisResult,
    ) -> str | None:
        assert self._client is not None
        try:
            content = self._client.get_file_content(repo.owner, repo.name, path, repo.branch)
        except Exception as exc:  # noqa: BLE001
            code: CodeWarningCode = "FETCH_ERROR"
            message = str(exc)
            if "permission" in message.lower() or "401" in message or "403" in message:
                code = "PERMISSION_DENIED"
            elif "rate" in message.lower() or "429" in message:
                code = "RATE_LIMITED"
            result.warnings.append(
                CodeWarning(code=code, message=f"{path}: {message}", file=path)
            )
            return None

        if content is None:
            result.warnings.append(
                CodeWarning(
                    code="NOT_FOUND",
                    message=f"{path} was not found in {repo.owner}/{repo.name}@{repo.branch}.",
                    file=path,
                    recoverable=True,
                )
            )
            return None

        result.files_fetched.append(path)
        return content

    def _scan_code_patterns(
        self,
        repo: RepoContext,
        path: str,
        content: str,
        result: CodeAnalysisResult,
    ) -> None:
        lines = content.splitlines()
        jdbc_line_indices: list[int] = []

        for pattern in CODE_PATTERNS:
            if pattern.name == "jdbc_without_partitioning":
                # Handled separately after collecting all JDBC line indices
                for line_idx, line in enumerate(lines, start=1):
                    if pattern.regex.search(line):
                        jdbc_line_indices.append(line_idx)
                continue

            for line_idx, line in enumerate(lines, start=1):
                if not pattern.regex.search(line):
                    continue
                excerpt = redact(_bounded_excerpt(lines, line_idx - 1, _MAX_EXCERPT_CHARS))
                source_uri = self._client.file_url(  # type: ignore[union-attr]
                    repo.owner, repo.name, path, repo.branch, line_idx
                )
                result.evidence.append(
                    EvidenceItem(
                        id=_ev_id(),
                        source="code",
                        source_uri=source_uri,
                        severity=pattern.severity,
                        signal=f"{path}:{line_idx} — {pattern.signal}",
                        excerpt=excerpt,
                        redacted=True,
                    )
                )

        # JDBC: check each JDBC call site for presence of numPartitions nearby
        for jdbc_line_idx in jdbc_line_indices:
            has_partition = _jdbc_has_partitioning(lines, jdbc_line_idx - 1, _JDBC_CONTEXT_LINES)
            pattern = next(p for p in CODE_PATTERNS if p.name == "jdbc_without_partitioning")
            severity: EvidenceSeverity = "low" if has_partition else "medium"
            signal = (
                f"{path}:{jdbc_line_idx} — JDBC {'has' if has_partition else 'is missing'} "
                "numPartitions/partitionColumn options."
            ) if not has_partition else (
                f"{path}:{jdbc_line_idx} — JDBC source detected with partitioning options present."
            )
            if not has_partition:
                source_uri = self._client.file_url(  # type: ignore[union-attr]
                    repo.owner, repo.name, path, repo.branch, jdbc_line_idx
                )
                result.evidence.append(
                    EvidenceItem(
                        id=_ev_id(),
                        source="code",
                        source_uri=source_uri,
                        severity=severity,
                        signal=signal,
                        excerpt=redact(_bounded_excerpt(lines, jdbc_line_idx - 1, _MAX_EXCERPT_CHARS)),
                        redacted=True,
                    )
                )

    def _detect_missing_dependencies(
        self,
        log_evidence: list[EvidenceItem],
        dep_contents: dict[str, str],
        result: CodeAnalysisResult,
    ) -> None:
        missing: list[str] = []
        for item in log_evidence:
            text = "\n".join(filter(None, [item.signal, item.excerpt]))
            for match in _MISSING_MODULE_RE.finditer(text):
                module = match.group(1).strip()
                if module and not _dependency_present(module, dep_contents):
                    missing.append(module)
            for match in _MISSING_CLASS_RE.finditer(text):
                class_name = match.group(1).strip()
                if class_name:
                    missing.append(class_name)

        result.missing_dependencies = _unique(missing)

        for module in result.missing_dependencies:
            result.evidence.append(
                EvidenceItem(
                    id=_ev_id(),
                    source="code",
                    severity="high",
                    signal=f"Dependency '{module}' is referenced in log evidence but not found in dependency manifests.",
                    excerpt=None,
                    redacted=True,
                )
            )

    def _map_stack_traces(
        self,
        repo: RepoContext,
        log_evidence: list[EvidenceItem],
        result: CodeAnalysisResult,
    ) -> None:
        seen: set[tuple[str, int | None]] = set()

        for item in log_evidence:
            text = "\n".join(filter(None, [item.signal, item.excerpt]))

            for match in _PYTHON_TRACE_RE.finditer(text):
                file_path = match.group(1)
                line_num = int(match.group(2))
                func = match.group(3)
                key = (file_path, line_num)
                if key in seen:
                    continue
                seen.add(key)
                # Attempt to fetch source lines from GitHub
                excerpt = self._fetch_source_excerpt(repo, file_path, line_num)
                result.stack_trace_refs.append(
                    StackTraceRef(
                        file=file_path,
                        line_number=line_num,
                        function=func,
                        matched_source_excerpt=excerpt,
                    )
                )

            for match in _JVM_TRACE_RE.finditer(text):
                method = match.group(1)
                file_name = match.group(2)
                line_num = int(match.group(3))
                key = (file_name, line_num)
                if key in seen:
                    continue
                seen.add(key)
                result.stack_trace_refs.append(
                    StackTraceRef(
                        file=file_name,
                        line_number=line_num,
                        function=method,
                        matched_source_excerpt=None,
                    )
                )

    def _fetch_source_excerpt(
        self,
        repo: RepoContext,
        file_path: str,
        line_num: int,
    ) -> str | None:
        assert self._client is not None
        # Only attempt to fetch files that look like they belong to the repo
        # (not stdlib, not site-packages)
        if not _looks_like_repo_file(file_path):
            return None
        try:
            content = self._client.get_file_content(repo.owner, repo.name, file_path, repo.branch)
        except Exception:  # noqa: BLE001
            return None
        if not content:
            return None
        lines = content.splitlines()
        return redact(_bounded_excerpt(lines, line_num - 1, _MAX_EXCERPT_CHARS))

    def _build_recommendations(self, result: CodeAnalysisResult) -> None:
        seen_titles: set[str] = set()

        for item in result.evidence:
            pattern = _pattern_for_signal(item.signal)
            if pattern is None:
                continue
            if pattern.recommendation_title in seen_titles:
                continue
            seen_titles.add(pattern.recommendation_title)
            result.recommendations.append(
                Recommendation(
                    recommendation_id=f"code-{_ev_id()}",
                    type=pattern.recommendation_type,  # type: ignore[arg-type]
                    title=pattern.recommendation_title,
                    reason=f"Code pattern `{pattern.name}` detected in Spark job source. Evidence: {item.id}.",
                    risk=pattern.risk,  # type: ignore[arg-type]
                    pr_ready=True,
                    validation_steps=["Re-run the Spark job and confirm the pattern is no longer present."],
                    rollback_steps=["Revert the code change if the job performance regresses."],
                )
            )

        if result.missing_dependencies:
            title = "Add missing dependencies to requirements.txt or bootstrap action"
            if title not in seen_titles:
                seen_titles.add(title)
                result.recommendations.append(
                    Recommendation(
                        recommendation_id=f"code-dep-{_ev_id()}",
                        type="DEPENDENCY",
                        title=title,
                        reason=(
                            f"Missing packages detected in log evidence: {', '.join(result.missing_dependencies[:5])}. "
                            "Add them to the dependency manifest or EMR bootstrap action."
                        ),
                        risk="low",
                        pr_ready=True,
                        validation_steps=["Re-run the Spark step and confirm the ImportError is gone."],
                        rollback_steps=["Remove the added dependency if it causes version conflicts."],
                    )
                )


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _ev_id() -> str:
    return f"code-{uuid.uuid4().hex[:8]}"


def _bounded_excerpt(lines: list[str], zero_idx: int, max_chars: int) -> str:
    start = max(0, zero_idx - 2)
    end = min(len(lines), zero_idx + 5)
    excerpt = "\n".join(lines[start:end])
    return excerpt[:max_chars]


def _jdbc_has_partitioning(lines: list[str], zero_idx: int, context: int) -> bool:
    start = max(0, zero_idx - context)
    end = min(len(lines), zero_idx + context)
    window = "\n".join(lines[start:end])
    return bool(re.search(r'(?i)(numPartitions|partitionColumn)', window))


def _dependency_present(module: str, dep_contents: dict[str, str]) -> bool:
    normalised = module.lower().replace("_", "-").replace(".", "-")
    for content in dep_contents.values():
        if normalised in content.lower() or module.lower() in content.lower():
            return True
    return False


def _looks_like_repo_file(path: str) -> bool:
    skip_prefixes = ("/usr/", "/opt/", "site-packages", "<", "venv/", ".venv/")
    return not any(path.startswith(p) or p in path for p in skip_prefixes)


def _pattern_for_signal(signal: str) -> CodePattern | None:
    for pattern in CODE_PATTERNS:
        if pattern.name in signal.lower() or pattern.signal.split(" ")[0].lower() in signal.lower():
            return pattern
    return None


def _unique(items: Any) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
