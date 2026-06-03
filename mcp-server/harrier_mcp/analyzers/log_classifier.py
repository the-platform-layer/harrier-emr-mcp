"""Rule-based classifier for EMR/Spark evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem, EvidenceSeverity
from harrier_mcp.models.finding import Finding, FindingCategory


SEVERITY_RANK = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


class ClassificationResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def primary_finding(self) -> Finding:
        return self.findings[0]


@dataclass(frozen=True)
class ClassificationRule:
    category: FindingCategory
    regex: re.Pattern[str]
    summary: str
    affected_component: str
    severity: EvidenceSeverity
    base_confidence: float
    source_hints: tuple[str, ...] = ()

    def matches(self, evidence: EvidenceItem) -> bool:
        if self.source_hints and evidence.source not in self.source_hints:
            return False
        return bool(self.regex.search(_evidence_text(evidence)))


RULES: tuple[ClassificationRule, ...] = (
    ClassificationRule(
        category="EKS_IMAGE_PULL_FAILURE",
        regex=re.compile(r"(?is)(eks image pull failure|imagepullbackoff|errimagepull|invalidimagename|registryunavailable)"),
        summary="An EMR on EKS pod cannot pull or validate its container image.",
        affected_component="kubernetes-image",
        severity="high",
        base_confidence=0.9,
    ),
    ClassificationRule(
        category="EKS_DRIVER_POD_FAILED",
        regex=re.compile(r"(?is)(eks driver pod failed|driver pod.{0,160}(failed|error|crashloopbackoff|oomkilled|terminated))"),
        summary="The EMR on EKS Spark driver pod failed before or during job execution.",
        affected_component="kubernetes-driver-pod",
        severity="critical",
        base_confidence=0.92,
    ),
    ClassificationRule(
        category="EKS_EXECUTOR_POD_EVICTED",
        regex=re.compile(r"(?is)(eks executor pod evicted|executor pod.{0,160}evicted|role=executor.{0,160}evicted)"),
        summary="A Spark executor pod was evicted by Kubernetes, usually due to node resource pressure.",
        affected_component="kubernetes-executor-pod",
        severity="high",
        base_confidence=0.9,
    ),
    ClassificationRule(
        category="EKS_POD_PENDING",
        regex=re.compile(r"(?is)(eks pod pending|pod .{0,120}pending|unschedulable|0/\d+ nodes are available|insufficient (cpu|memory))"),
        summary="An EMR on EKS pod is pending or unschedulable instead of running.",
        affected_component="kubernetes-scheduler",
        severity="high",
        base_confidence=0.88,
    ),
    ClassificationRule(
        category="KMS_ACCESS_DENIED",
        regex=re.compile(
            r"(?is)((kms|kms:decrypt|kms key).{0,120}(access(?:\s|-)?denied|not authorized|denied)"
            r"|(access(?:\s|-)?denied|not authorized|denied).{0,120}(kms|kms:decrypt|kms key))"
        ),
        summary="KMS permissions prevent Spark or EMR from reading or writing encrypted data.",
        affected_component="kms",
        severity="high",
        base_confidence=0.88,
    ),
    ClassificationRule(
        category="S3_ACCESS_DENIED",
        regex=re.compile(
            r"(?is)((s3://|amazon s3|s3a://|bucket|key).{0,160}"
            r"(access(?:\s|-)?denied|403 forbidden|not authorized|permission denied)"
            r"|(access(?:\s|-)?denied|403 forbidden|not authorized|permission denied).{0,160}"
            r"(s3://|amazon s3|s3a://|bucket|key))"
        ),
        summary="S3 permissions prevent the job from reading or writing an object path.",
        affected_component="s3",
        severity="high",
        base_confidence=0.86,
    ),
    ClassificationRule(
        category="S3_PATH_MISSING",
        regex=re.compile(
            r"(?is)(nosuchkey|no such key|nosuchbucket|no such bucket|s3 path missing|"
            r"input path does not exist|path does not exist|"
            r"filenotfoundexception.{0,160}(s3://|s3a://)|"
            r"(s3://|s3a://)[^\s'\"<>]+(?:\s|:)+(not found|404|does not exist))"
        ),
        summary="The Spark job references an S3 bucket, key, or prefix that does not exist.",
        affected_component="s3",
        severity="medium",
        base_confidence=0.82,
    ),
    ClassificationRule(
        category="DRIVER_OOM",
        regex=re.compile(
            r"(?is)("
            r"driver\b.{0,160}(outofmemoryerror|java heap space|gc overhead limit exceeded|oomkilled)"
            r"|outofmemoryerror.{0,160}driver heap"
            r"|driver container.{0,160}(exceeding physical memory|killed by yarn for exceeding memory)"
            r")"
        ),
        summary="The Spark driver ran out of memory.",
        affected_component="spark-driver",
        severity="critical",
        base_confidence=0.9,
        source_hints=("driver_logs", "controller_logs", "s3_logs"),
    ),
    ClassificationRule(
        category="EXECUTOR_OOM",
        regex=re.compile(r"(?is)(executor|container).{0,160}(outofmemoryerror|java heap space|killed by yarn for exceeding memory|exceeding physical memory|oomkilled)"),
        summary="A Spark executor or YARN container ran out of memory.",
        affected_component="spark-executor",
        severity="critical",
        base_confidence=0.9,
    ),
    ClassificationRule(
        category="MEMORY_OVERHEAD",
        regex=re.compile(r"(?is)(memory overhead|overhead memory|pmem|vmem|exceeded memory limits|container killed by yarn for exceeding memory)"),
        summary="YARN memory overhead or container memory limits are too low for the workload.",
        affected_component="yarn",
        severity="high",
        base_confidence=0.84,
    ),
    ClassificationRule(
        category="EXECUTOR_LOST",
        regex=re.compile(r"(?is)(executor lost|lost executor|container.*exited|container.*killed|remote rpc client disassociated)"),
        summary="A Spark executor or YARN container was lost during the job.",
        affected_component="spark-executor",
        severity="high",
        base_confidence=0.82,
    ),
    ClassificationRule(
        category="DATA_SKEW",
        regex=re.compile(r"(?is)(data skew|skewed key|skew ratio|long.?tail task|hot partition|one task processed|straggler task)"),
        summary="Skewed data distribution is causing uneven task runtimes.",
        affected_component="spark",
        severity="high",
        base_confidence=0.84,
    ),
    ClassificationRule(
        category="SHUFFLE_SPILL",
        regex=re.compile(r"(?is)(shuffle spill|memory bytes spilled|disk bytes spilled|spill(ed)? to disk)"),
        summary="Spark shuffle spill is slowing the job or exhausting local disk.",
        affected_component="spark",
        severity="medium",
        base_confidence=0.82,
    ),
    ClassificationRule(
        category="DEPENDENCY_VERSION_CONFLICT",
        regex=re.compile(r"(?is)(nosuchmethoderror|abstractmethoderror|incompatibleclasschangeerror|version conflict|binary incompatib|jar hell)"),
        summary="A dependency version conflict is breaking the Spark runtime.",
        affected_component="dependency",
        severity="high",
        base_confidence=0.86,
    ),
    ClassificationRule(
        category="DEPENDENCY_MISSING",
        regex=re.compile(r"(?is)(modulenotfounderror|classnotfoundexception|noclassdeffounderror|no module named|cannot find module)"),
        summary="The Spark job is missing a Python or JVM dependency.",
        affected_component="dependency",
        severity="high",
        base_confidence=0.86,
    ),
    ClassificationRule(
        category="HDFS_FULL",
        regex=re.compile(r"(?is)(no space left on device|disk.?full|hdfs.*(space|capacity)|dfs used|local dirs are full)"),
        summary="HDFS or local node storage is full or under pressure.",
        affected_component="storage",
        severity="high",
        base_confidence=0.84,
    ),
    ClassificationRule(
        category="DB_LOCK_TIMEOUT",
        regex=re.compile(r"(?is)(lock timeout|deadlock detected|could not obtain lock|waiting for.*lock|blocked by pid)"),
        summary="Database locks are blocking the Spark JDBC workload.",
        affected_component="database",
        severity="high",
        base_confidence=0.88,
    ),
    ClassificationRule(
        category="DB_CONNECTION_FAILURE",
        regex=re.compile(r"(?is)(psqlexception|jdbc).{0,180}(connection refused|connection timed out|authentication failed|too many connections|could not connect|unknownhostexception)"),
        summary="Spark cannot establish or maintain the JDBC database connection.",
        affected_component="database",
        severity="high",
        base_confidence=0.86,
    ),
    ClassificationRule(
        category="DB_PARTITION_HOTSPOT",
        regex=re.compile(r"(?is)(jdbc partition|partitioncolumn|numpartitions|lowerbound|upperbound|partition hotspot|poor jdbc partition)"),
        summary="JDBC partitioning is uneven or too narrow, causing a database read/write hotspot.",
        affected_component="database",
        severity="medium",
        base_confidence=0.78,
    ),
    ClassificationRule(
        category="DB_LARGE_JOIN_SPILL",
        regex=re.compile(r"(?is)(large join|hash join spill|join spill|temp file|external merge|work_mem|db-side join)"),
        summary="A large database or Spark join is spilling or scanning too much data.",
        affected_component="database",
        severity="medium",
        base_confidence=0.78,
    ),
    ClassificationRule(
        category="DB_BAD_SQL_PLAN",
        regex=re.compile(r"(?is)(bad sql plan|sequential scan|seq scan|nested loop|bad join order|explain.*json|stale statistics)"),
        summary="SQL plan evidence suggests an inefficient query plan.",
        affected_component="database",
        severity="medium",
        base_confidence=0.78,
    ),
    ClassificationRule(
        category="DB_MISSING_INDEX",
        regex=re.compile(r"(?is)(missing index|no usable index|index recommendation|create index|seq scan.*missing)"),
        summary="Database diagnostics suggest a missing or ineffective index.",
        affected_component="database",
        severity="medium",
        base_confidence=0.86,
    ),
    ClassificationRule(
        category="DB_QUERY_PERFORMANCE",
        regex=re.compile(r"(?is)(slow query|query has been active|long-running query|active db query|db wait event|wait event)"),
        summary="Database query execution is slow enough to delay the Spark job.",
        affected_component="database",
        severity="medium",
        base_confidence=0.74,
    ),
    ClassificationRule(
        category="LIVY_SESSION_FAILURE",
        regex=re.compile(r"(?is)(livy).{0,160}(session.*failed|session.*dead|session.*error|could not create session|batch.*failed)"),
        summary="Livy failed to create or maintain the Spark session.",
        affected_component="livy",
        severity="high",
        base_confidence=0.84,
    ),
    ClassificationRule(
        category="BAD_INPUT_DATA",
        regex=re.compile(r"(?is)(malformed|corrupt|cannot parse|schema mismatch|bad record|csv malformed|json parse error|parquet.*corrupt)"),
        summary="The Spark job encountered malformed or schema-incompatible input data.",
        affected_component="input-data",
        severity="medium",
        base_confidence=0.82,
    ),
    ClassificationRule(
        category="CLUSTER_CAPACITY",
        regex=re.compile(r"(?is)(pending containers|insufficient capacity|no available resources|containers pending|yarn queue|capacity scheduler)"),
        summary="The EMR/YARN cluster lacks enough available resources for the workload.",
        affected_component="cluster",
        severity="high",
        base_confidence=0.82,
    ),
    ClassificationRule(
        category="OUTPUT_PATH_CONFLICT",
        regex=re.compile(
            r"(?is)(path.{0,120}already exists|already exists.{0,120}path|"
            r"analysisexception.{0,120}already exists|output.{0,120}already exists|"
            r"\[path_already_exists\])"
        ),
        summary="The Spark job tried to write to an S3 path that already contains data.",
        affected_component="s3",
        severity="medium",
        base_confidence=0.86,
    ),
    ClassificationRule(
        category="PYTHON_WORKER_CRASH",
        regex=re.compile(
            r"(?is)(python worker.{0,80}(exited|crashed|died)|"
            r"an exception was thrown from the python worker|"
            r"pyspark.{0,80}exception.{0,160}python worker|"
            r"python udf.{0,80}(failed|error|exception))"
        ),
        summary="A Python worker process crashed or raised an unhandled exception in a UDF.",
        affected_component="spark-python-worker",
        severity="high",
        base_confidence=0.86,
    ),
    ClassificationRule(
        category="METASTORE_ERROR",
        regex=re.compile(
            r"(?is)(glue.{0,80}metastore|metastore.{0,80}error|"
            r"table or view not found|nosuchTableException|nosuchDatabaseException|"
            r"entitynotfoundexception.{0,160}(table|database)|"
            r"(table|database).{0,80}not found.{0,80}(glue|catalog|metastore)|"
            r"hive.*no such table|table.{0,40}not found in (database|catalog|glue))"
        ),
        summary="The Spark job references a table or database that does not exist in the Glue Data Catalog or Hive metastore.",
        affected_component="glue-metastore",
        severity="medium",
        base_confidence=0.85,
    ),
    ClassificationRule(
        category="BOOTSTRAP_FAILURE",
        regex=re.compile(r"(?is)(bootstrap action|bootstrap failed|bootstrap script|on-node-startup).*?(failed|exit code|error)"),
        summary="An EMR bootstrap action failed before the job could run normally.",
        affected_component="bootstrap",
        severity="high",
        base_confidence=0.84,
    ),
    ClassificationRule(
        category="RUNNING_JOB_DATA_DELAY",
        regex=re.compile(r"(?is)(running job data delay|still running.*(skew|shuffle|partition)|active stage.*long-tail|oversized partition)"),
        summary="The job is still running and appears delayed by data shape or Spark stage skew.",
        affected_component="spark",
        severity="high",
        base_confidence=0.9,
    ),
    ClassificationRule(
        category="RUNNING_JOB_RESOURCE_DELAY",
        regex=re.compile(r"(?is)(running job resource delay|still running.*(pending containers|resource pressure)|yarn memory availability is low|executor allocation)"),
        summary="The job is still running and appears delayed by YARN or cluster resource pressure.",
        affected_component="cluster",
        severity="high",
        base_confidence=0.9,
    ),
    ClassificationRule(
        category="RUNNING_JOB_DB_DELAY",
        regex=re.compile(r"(?is)(running job db delay|spark jdbc stage is active|database query has been active|db-side work delaying)"),
        summary="The job is still running and appears delayed by database-side work.",
        affected_component="database",
        severity="high",
        base_confidence=0.9,
    ),
)


def classify_evidence(evidence: list[EvidenceItem]) -> ClassificationResult:
    grouped: dict[FindingCategory, tuple[ClassificationRule, list[EvidenceItem]]] = {}

    for item in evidence:
        for rule in RULES:
            if not rule.matches(item):
                continue
            if rule.category not in grouped:
                grouped[rule.category] = (rule, [])
            grouped[rule.category][1].append(item)

    findings = [
        _finding_from_group(index=index + 1, category=category, rule=rule, evidence=items)
        for index, (category, (rule, items)) in enumerate(grouped.items())
    ]
    findings.sort(key=_finding_sort_key, reverse=True)

    if not findings:
        return ClassificationResult(
            findings=[
                Finding(
                    finding_id="finding-001",
                    category="UNKNOWN",
                    severity="low",
                    confidence=0.1,
                    summary="No known Harrier failure pattern matched the available evidence.",
                    evidence_ids=[item.id for item in evidence],
                    affected_component="unknown",
                )
            ],
            warnings=["No classifier rules matched the supplied evidence."],
        )

    return ClassificationResult(findings=findings)


def _finding_from_group(
    *,
    index: int,
    category: FindingCategory,
    rule: ClassificationRule,
    evidence: list[EvidenceItem],
) -> Finding:
    severity = _max_severity([item.severity for item in evidence] + [rule.severity])
    confidence = min(
        0.95,
        rule.base_confidence
        + 0.04 * max(0, len(evidence) - 1)
        + (0.03 if severity == "critical" else 0),
    )
    return Finding(
        finding_id=f"finding-{index:03d}",
        category=category,
        severity=severity,
        confidence=round(confidence, 2),
        summary=rule.summary,
        evidence_ids=[item.id for item in evidence],
        affected_component=rule.affected_component,
    )


def _finding_sort_key(finding: Finding) -> tuple[int, float]:
    return (SEVERITY_RANK.get(finding.severity, 0), finding.confidence)


def _max_severity(severities: list[EvidenceSeverity | str]) -> str:
    return max(severities, key=lambda severity: SEVERITY_RANK.get(str(severity), 0))


def _evidence_text(evidence: EvidenceItem) -> str:
    return "\n".join(
        value
        for value in [
            evidence.source,
            evidence.signal,
            evidence.excerpt,
        ]
        if value
    )
