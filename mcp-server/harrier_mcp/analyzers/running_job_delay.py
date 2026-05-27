"""Rule-based diagnosis for Spark jobs that are still running."""

from __future__ import annotations

from dataclasses import dataclass

from harrier_mcp.models.finding import FindingCategory
from harrier_mcp.models.investigation import InvestigationInput, RunningJobDiagnosticSignals
from harrier_mcp.models.tool_contracts import (
    EvidenceSummary,
    RecommendationSummary,
    RootCauseSummary,
)


@dataclass(frozen=True)
class DelayCandidate:
    category: FindingCategory
    score: float
    summary: str
    affected_component: str
    evidence: list[EvidenceSummary]
    recommendations: list[RecommendationSummary]

    @property
    def confidence(self) -> float:
        return min(0.95, max(0.1, self.score))


@dataclass(frozen=True)
class RunningJobDelayAnalysis:
    root_cause: RootCauseSummary
    evidence_summary: list[EvidenceSummary]
    recommendations: list[RecommendationSummary]


def analyze_running_job_delay(
    request: InvestigationInput,
) -> RunningJobDelayAnalysis | None:
    """Return a delay diagnosis when the target Spark job is still running."""

    if request.job_state != "running":
        return None

    signals = request.diagnostic_signals
    if signals is None:
        return _insufficient_evidence()

    candidates = [
        _db_delay_candidate(signals),
        _resource_delay_candidate(signals),
        _data_delay_candidate(signals),
    ]
    scored = [candidate for candidate in candidates if candidate is not None]

    if not scored:
        return _insufficient_evidence()

    winner = max(scored, key=lambda candidate: candidate.score)
    return RunningJobDelayAnalysis(
        root_cause=RootCauseSummary(
            category=winner.category,
            summary=winner.summary,
            confidence=winner.confidence,
            affected_component=winner.affected_component,
        ),
        evidence_summary=winner.evidence,
        recommendations=winner.recommendations,
    )


def _db_delay_candidate(signals: RunningJobDiagnosticSignals) -> DelayCandidate | None:
    score = 0.0
    evidence: list[EvidenceSummary] = []

    if signals.jdbc_stage_active:
        score += 0.25
        evidence.append(
            EvidenceSummary(
                source="spark",
                signal="A Spark JDBC stage is active while the application is still running.",
                severity="medium",
            )
        )
    if signals.active_db_query_seconds and signals.active_db_query_seconds >= 300:
        score += 0.35
        evidence.append(
            EvidenceSummary(
                source="db",
                signal=f"Database query has been active for {signals.active_db_query_seconds:.0f}s.",
                severity="high",
            )
        )
    if signals.db_wait_event:
        score += 0.2
        evidence.append(
            EvidenceSummary(
                source="db",
                signal=f"Database wait event observed: {signals.db_wait_event}.",
                severity="high",
            )
        )
    if signals.db_plan_summary:
        score += 0.2
        evidence.append(
            EvidenceSummary(
                source="db",
                signal=f"SQL plan evidence: {signals.db_plan_summary}.",
                severity="medium",
            )
        )

    if score < 0.35:
        return None

    return DelayCandidate(
        category="RUNNING_JOB_DB_DELAY",
        score=score,
        summary=(
            "The Spark job is still running and the strongest evidence points to DB-side "
            "work delaying a JDBC stage."
        ),
        affected_component="database",
        evidence=evidence,
        recommendations=[
            RecommendationSummary(
                type="DB",
                title="Review JDBC query plan and add a safe SQL/index change if confirmed",
                risk="medium",
                pr_ready=True,
            ),
            RecommendationSummary(
                type="SPARK_CONFIG",
                title="Check JDBC bounds, partition column, and predicate pushdown",
                risk="low",
                pr_ready=True,
            ),
        ],
    )


def _resource_delay_candidate(signals: RunningJobDiagnosticSignals) -> DelayCandidate | None:
    score = 0.0
    evidence: list[EvidenceSummary] = []

    if signals.pending_containers and signals.pending_containers > 0:
        score += 0.35
        evidence.append(
            EvidenceSummary(
                source="yarn",
                signal=f"{signals.pending_containers} YARN container(s) pending.",
                severity="high",
            )
        )
    if (
        signals.yarn_memory_available_percent is not None
        and signals.yarn_memory_available_percent <= 15
    ):
        score += 0.25
        evidence.append(
            EvidenceSummary(
                source="metrics",
                signal=(
                    "YARN memory availability is low "
                    f"({signals.yarn_memory_available_percent:.1f}%)."
                ),
                severity="high",
            )
        )
    if signals.executor_failures and signals.executor_failures >= 2:
        score += 0.2
        evidence.append(
            EvidenceSummary(
                source="spark",
                signal=f"{signals.executor_failures} executor failure(s) during the running job.",
                severity="medium",
            )
        )
    if signals.node_unhealthy_count and signals.node_unhealthy_count > 0:
        score += 0.2
        evidence.append(
            EvidenceSummary(
                source="metrics",
                signal=f"{signals.node_unhealthy_count} unhealthy node(s) reported.",
                severity="high",
            )
        )

    if score < 0.35:
        return None

    return DelayCandidate(
        category="RUNNING_JOB_RESOURCE_DELAY",
        score=score,
        summary=(
            "The Spark job is still running and appears delayed by cluster resource "
            "pressure or executor allocation constraints."
        ),
        affected_component="cluster",
        evidence=evidence,
        recommendations=[
            RecommendationSummary(
                type="SPARK_CONFIG",
                title="Tune executor sizing, memory overhead, and dynamic allocation limits",
                risk="medium",
                pr_ready=True,
            ),
            RecommendationSummary(
                type="RUNBOOK",
                title="Validate EMR cluster capacity before increasing workload concurrency",
                risk="medium",
                pr_ready=False,
            ),
        ],
    )


def _data_delay_candidate(signals: RunningJobDiagnosticSignals) -> DelayCandidate | None:
    score = 0.0
    evidence: list[EvidenceSummary] = []

    if signals.skew_ratio and signals.skew_ratio >= 5:
        score += 0.35
        evidence.append(
            EvidenceSummary(
                source="spark",
                signal=f"Task/input skew ratio is {signals.skew_ratio:.1f}x.",
                severity="high",
            )
        )
    if signals.shuffle_spill_mb and signals.shuffle_spill_mb >= 1024:
        score += 0.25
        evidence.append(
            EvidenceSummary(
                source="spark",
                signal=f"Shuffle spill is {signals.shuffle_spill_mb:.0f} MB.",
                severity="high",
            )
        )
    if _has_long_tail_task(signals):
        runtime_ratio = signals.max_task_runtime_minutes / signals.median_task_runtime_minutes
        score += 0.25
        evidence.append(
            EvidenceSummary(
                source="spark",
                signal=f"Longest task is {runtime_ratio:.1f}x slower than median task runtime.",
                severity="high",
            )
        )
    if signals.input_gb and signals.input_gb >= 100 and (signals.active_task_count or 0) <= 4:
        score += 0.15
        evidence.append(
            EvidenceSummary(
                source="spark",
                signal=(
                    f"{signals.input_gb:.1f} GB input is being processed by "
                    f"{signals.active_task_count or 0} active task(s)."
                ),
                severity="medium",
            )
        )

    if score < 0.35:
        return None

    return DelayCandidate(
        category="RUNNING_JOB_DATA_DELAY",
        score=score,
        summary=(
            "The Spark job is still running and appears delayed by data shape, skew, "
            "shuffle spill, or oversized partitions."
        ),
        affected_component="spark",
        evidence=evidence,
        recommendations=[
            RecommendationSummary(
                type="SPARK_CONFIG",
                title="Adjust shuffle partitions and partition sizing for the active stage",
                risk="low",
                pr_ready=True,
            ),
            RecommendationSummary(
                type="CODE",
                title="Review join keys, skew salting, predicate pushdown, and pre-aggregation",
                risk="medium",
                pr_ready=True,
            ),
        ],
    )


def _has_long_tail_task(signals: RunningJobDiagnosticSignals) -> bool:
    if not signals.max_task_runtime_minutes or not signals.median_task_runtime_minutes:
        return False
    if signals.median_task_runtime_minutes == 0:
        return False
    return signals.max_task_runtime_minutes / signals.median_task_runtime_minutes >= 4


def _insufficient_evidence() -> RunningJobDelayAnalysis:
    return RunningJobDelayAnalysis(
        root_cause=RootCauseSummary(
            category="UNKNOWN",
            summary=(
                "The Spark job is still running, but Harrier does not yet have enough "
                "Spark, YARN, CloudWatch, or DB evidence to identify the delay driver."
            ),
            confidence=0.1,
            affected_component="unknown",
        ),
        evidence_summary=[
            EvidenceSummary(
                source="investigation",
                signal="Job state is running, but delay-specific diagnostic signals are missing.",
                severity="medium",
            )
        ],
        recommendations=[
            RecommendationSummary(
                type="RUNBOOK",
                title="Collect active Spark stage, YARN allocation, CloudWatch, and DB wait evidence",
                risk="low",
                pr_ready=False,
            )
        ],
    )
