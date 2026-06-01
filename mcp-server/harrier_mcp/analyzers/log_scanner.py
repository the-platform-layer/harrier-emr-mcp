from __future__ import annotations

import re
from dataclasses import dataclass

from harrier_mcp.models.evidence import EvidenceItem, EvidenceSeverity
from harrier_mcp.safety.prompt_injection import is_suspicious_evidence_text
from harrier_mcp.safety.redaction import redact


DEFAULT_EXCERPT_CHARS = 900


@dataclass(frozen=True)
class PatternRule:
    name: str
    regex: re.Pattern[str]
    signal: str
    severity: EvidenceSeverity


PATTERN_RULES = [
    PatternRule(
        name="executor_oom",
        regex=re.compile(
            r"(?i)((?<!on)outofmemoryerror|container killed by yarn for exceeding memory|java heap space)"
        ),
        signal="Log contains an out-of-memory or YARN memory kill signal.",
        severity="critical",
    ),
    PatternRule(
        name="s3_access_denied",
        regex=re.compile(r"(?i)(accessdenied|access denied|403 forbidden)"),
        signal="Log contains an S3 or AWS access denied signal.",
        severity="high",
    ),
    PatternRule(
        name="s3_path_missing",
        regex=re.compile(
            r"(?i)(nosuchkey|no such key|path_not_found|"
            r"path does not exist|input path does not exist)"
        ),
        signal="Log contains an S3 path missing or object-not-found signal.",
        severity="medium",
    ),
    PatternRule(
        name="kms_access_denied",
        regex=re.compile(r"(?i)(kms.*access.?denied|access.?denied.*kms|kms:decrypt)"),
        signal="Log contains a KMS access denied signal.",
        severity="high",
    ),
    PatternRule(
        name="missing_dependency",
        regex=re.compile(
            r"(?i)(modulenotfounderror|classnotfoundexception|nosuchmethoderror|noclassdeffounderror)"
        ),
        signal="Log contains a missing or incompatible dependency signal.",
        severity="high",
    ),
    PatternRule(
        name="bad_input_data",
        regex=re.compile(r"(?i)(malformed|corrupt|cannot parse|schema mismatch|bad record)"),
        signal="Log contains a malformed input or schema mismatch signal.",
        severity="medium",
    ),
    PatternRule(
        name="data_skew",
        regex=re.compile(r"(?i)(data skew|skew ratio|hot partition|long.?tail task|straggler task)"),
        signal="Log contains a data skew or long-tail task signal.",
        severity="high",
    ),
    PatternRule(
        name="shuffle_spill",
        regex=re.compile(r"(?i)(shuffle spill|memory bytes spilled|disk bytes spilled)"),
        signal="Log contains a shuffle spill signal.",
        severity="medium",
    ),
    PatternRule(
        name="executor_lost",
        regex=re.compile(r"(?i)(executor lost|lost executor|container.*exited|container.*killed)"),
        signal="Log contains executor loss or container exit evidence.",
        severity="high",
    ),
    PatternRule(
        name="python_worker_crash",
        regex=re.compile(
            r"(?i)(python worker.{0,80}(exited|crashed|died)|"
            r"an exception was thrown from the python worker|"
            r"pythonexception|python udf.{0,80}(failed|error|exception))"
        ),
        signal="Log contains a Python worker crash or unhandled UDF exception.",
        severity="high",
    ),
    PatternRule(
        name="output_path_conflict",
        regex=re.compile(
            r"(?i)(path.{0,120}already exists|already exists.{0,120}path|"
            r"analysisexception.{0,80}already exists|\[path_already_exists\])"
        ),
        signal="Log contains an output path conflict (path already exists).",
        severity="medium",
    ),
    PatternRule(
        name="hdfs_full",
        regex=re.compile(r"(?i)(no space left on device|disk.?full|hdfs.*space)"),
        signal="Log contains local disk or HDFS capacity pressure.",
        severity="high",
    ),
    PatternRule(
        name="db_issue",
        regex=re.compile(
            r"(?i)(psqlexception|jdbc.{0,120}(exception|error|connection refused|connection timed out|"
            r"authentication failed|too many connections|could not connect|unknownhostexception)|"
            r"deadlock|lock timeout|connection refused|too many connections|"
            r"bad sql plan|sequential scan|seq scan|nested loop|bad join order|explain.*json|"
            r"stale statistics|missing index|large join|join spill|hash join spill|work_mem)"
        ),
        signal="Log contains JDBC or database error evidence.",
        severity="high",
    ),
    PatternRule(
        name="livy_session_failure",
        regex=re.compile(
            r"(?i)(livy).{0,160}(session.*failed|session.*dead|session.*error|batch.*failed|spark batch)"
        ),
        signal="Log contains Livy session failure evidence.",
        severity="high",
    ),
    PatternRule(
        name="metastore_error",
        regex=re.compile(
            r"(?i)(table or view not found|\[table_or_view_not_found\]|"
            r"nosuchTableException|nosuchDatabaseException|"
            r"entitynotfoundexception.{0,80}(table|database)|"
            r"glue.{0,80}metastore|table.{0,40}not found in (database|catalog|glue))"
        ),
        signal="Log contains a Glue Data Catalog or Hive metastore table-not-found signal.",
        severity="medium",
    ),
]


@dataclass
class LogScanResult:
    evidence: list[EvidenceItem]
    next_index: int
    prompt_injection_detected: bool = False


def scan_log_text(
    *,
    text: str,
    source: str,
    source_uri: str,
    evidence_index: int = 1,
    id_prefix: str = "ev-log",
) -> LogScanResult:
    evidence: list[EvidenceItem] = []
    next_index = evidence_index

    for rule in PATTERN_RULES:
        match = rule.regex.search(text)
        if not match:
            continue
        evidence.append(
            EvidenceItem(
                id=f"{id_prefix}-{next_index:03d}",
                source=source,
                source_uri=source_uri,
                severity=rule.severity,
                signal=rule.signal,
                excerpt=redact(excerpt_around(text, match)),
                redacted=True,
            )
        )
        next_index += 1

    return LogScanResult(
        evidence=evidence,
        next_index=next_index,
        prompt_injection_detected=is_suspicious_evidence_text(text),
    )


def excerpt_around(text: str, match: re.Match[str]) -> str:
    start = max(0, match.start() - DEFAULT_EXCERPT_CHARS // 3)
    end = min(len(text), match.end() + DEFAULT_EXCERPT_CHARS)
    return text[start:end].strip()
