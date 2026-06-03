"""Rule-based recommendation engine.

Maps each finding category to safe, advisory Recommendation objects.
No recommendation here applies changes directly to production — all output
is either advisory or PR-preview-ready.
"""

from __future__ import annotations

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.investigation import SparkRuntime
from harrier_mcp.models.recommendation import PatchHint, Recommendation


def recommend_for_finding(finding: Finding) -> list[Recommendation]:
    """Return recommendations for a single finding.

    Guarantees:
    - At least one recommendation is always returned.
    - No recommendation mutates production directly.
    - recommendation_ids are scoped to the finding_id.
    """
    factory = _FACTORIES.get(finding.category, _unknown)
    return factory(finding)


def recommend_for_findings(
    findings: list[Finding],
    *,
    runtime: SparkRuntime | None = None,
    evidence: list[EvidenceItem] | None = None,
    warnings: list[str] | None = None,
) -> list[Recommendation]:
    """Return deduplicated recommendations for a list of findings."""
    seen: set[str] = set()
    results: list[Recommendation] = []
    primary_categories = {finding.category for finding in findings}
    for finding in findings:
        if _is_secondary_finding(finding.category, primary_categories):
            continue
        for rec in recommend_for_finding(finding):
            if rec.recommendation_id not in seen:
                seen.add(rec.recommendation_id)
                results.append(rec)
    for rec in _runtime_recommendations(
        findings,
        runtime=runtime,
        evidence=evidence or [],
        warnings=warnings or [],
    ):
        if rec.recommendation_id not in seen:
            seen.add(rec.recommendation_id)
            results.append(rec)
    return results


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _rec_id(finding: Finding, index: int) -> str:
    return f"{finding.finding_id}-rec-{index:03d}"


def _evidence_note(finding: Finding) -> str:
    if not finding.evidence_ids:
        return ""
    ids = ", ".join(finding.evidence_ids[:5])
    return f" Supporting evidence: {ids}."


def _dag_patch_hint(changes: list[str]) -> PatchHint:
    return PatchHint(
        file="dags/",
        changes=changes,
    )


def _runtime_rec_id(finding: Finding, suffix: str) -> str:
    return f"{finding.finding_id}-rec-runtime-{suffix}"


def _is_secondary_finding(category: str, primary_categories: set[str]) -> bool:
    if category == "EXECUTOR_LOST" and (
        "EXECUTOR_OOM" in primary_categories or "MEMORY_OVERHEAD" in primary_categories
    ):
        return True
    return False


# ---------------------------------------------------------------------------
# Per-category factories
# ---------------------------------------------------------------------------

def _executor_oom(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="SPARK_CONFIG",
            title="Increase executor memory and memory overhead",
            reason=(
                "An executor or YARN container was killed due to an OutOfMemoryError or "
                "exceeding YARN memory limits. Raising spark.executor.memory and "
                "spark.executor.memoryOverhead gives each task more headroom."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the failing job and confirm no OOM errors in executor logs.",
                "Verify YARN container memory allocation matches the new settings.",
                "Check that total executor memory does not exceed node instance memory.",
            ],
            rollback_steps=[
                "Revert spark.executor.memory and spark.executor.memoryOverhead to prior values.",
                "Re-submit the job to confirm stable behaviour at the original settings.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.executor.memory=4g  # increase from current value",
                    "spark.executor.memoryOverhead=1024  # minimum 10% of executor memory",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="CODE",
            title="Review executor code for per-partition memory pressure",
            reason=(
                "Executor OOM is often caused by oversized partitions, large per-task "
                "allocations, expensive UDF state, or broadcast data that does not fit in "
                "executor heap. Audit the task code and partition sizing before changing "
                "driver settings."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Inspect executor-side functions, mapPartitions/UDF logic, and broadcast usage.",
                "Confirm no single task processes a partition larger than executor memory.",
            ],
            rollback_steps=[
                "Revert any code changes if the revised job produces incorrect output.",
            ],
        ),
    ]


def _driver_oom(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="SPARK_CONFIG",
            title="Increase Spark driver memory",
            reason=(
                "The Spark driver ran out of heap memory. Raising spark.driver.memory "
                "and spark.driver.memoryOverhead reduces the risk of driver-side OOM."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and confirm no driver OOM in stderr or driver logs.",
                "Verify the driver node instance type can accommodate the new driver memory.",
            ],
            rollback_steps=[
                "Revert spark.driver.memory and spark.driver.memoryOverhead to prior values.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.driver.memory=4g  # increase from current value",
                    "spark.driver.memoryOverhead=512",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="CODE",
            title="Eliminate driver-side data materialisation",
            reason=(
                "collect(), toPandas(), and similar operations move entire datasets to the "
                "driver heap. Replace them with distributed writes or sample-based inspection."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Search the job code for .collect(), toPandas(), take() on large DataFrames.",
                "Replace with df.write or df.sample() as appropriate.",
                "Re-run and confirm driver memory usage stays below the configured limit.",
            ],
            rollback_steps=[
                "Revert code changes if output is incorrect.",
            ],
        ),
    ]


def _memory_overhead(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="SPARK_CONFIG",
            title="Increase YARN memory overhead for executor containers",
            reason=(
                "YARN killed containers because off-heap memory (native code, Python workers, "
                "JVM overhead) exceeded the container limit. Increasing "
                "spark.executor.memoryOverhead prevents spurious container kills."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and confirm YARN does not report container memory violations.",
                "Review YARN NodeManager logs to verify containers stay within limits.",
            ],
            rollback_steps=[
                "Revert spark.executor.memoryOverhead to prior value.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.executor.memoryOverhead=2048  # raise to at least 10–20% of executor memory",
                ],
            ),
        ),
    ]


def _executor_lost(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="SPARK_CONFIG",
            title="Enable executor blacklisting and increase max task failure tolerance",
            reason=(
                "Spark lost one or more executors during the job. Enabling executor "
                "blacklisting and raising spark.task.maxFailures prevents a single "
                "flaky node from aborting the entire job."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and verify no executors are prematurely lost.",
                "Check CloudWatch node health metrics for repeated unhealthy nodes.",
            ],
            rollback_steps=[
                "Revert spark.blacklist.enabled and spark.task.maxFailures to prior values.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.blacklist.enabled=true",
                    "spark.task.maxFailures=8  # increase from default 4",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="RUNBOOK",
            title="Check EMR node health and instance spot interruptions",
            reason=(
                "Executor loss can be caused by spot instance reclamation or unhealthy "
                "YARN nodes. Check the EMR cluster events and instance health in the AWS console."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Open the EMR cluster detail page and check the Hardware tab for node health.",
                "Review CloudWatch EMR metrics for UnhealthyNodes.",
                "If using spot instances, consider switching the task group to on-demand.",
            ],
            rollback_steps=[],
        ),
    ]


def _data_skew(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="CODE",
            title="Apply skew salting or pre-aggregation to eliminate hot partitions",
            reason=(
                "Data skew causes a small number of tasks to process disproportionately "
                "large partitions while other executors are idle. Salting join keys, "
                "pre-aggregating data, or using Spark AQE skew join hints distributes work evenly."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Re-run the job with AQE enabled and verify task runtime distribution narrows.",
                "Check Spark UI stage detail for reduced max task duration.",
            ],
            rollback_steps=[
                "Revert salting logic if output aggregation is incorrect.",
            ],
            patch_hint=PatchHint(
                file="spark-jobs/",
                changes=[
                    "Enable spark.sql.adaptive.enabled=true and spark.sql.adaptive.skewJoin.enabled=true",
                    "Or apply key salting before the skewed join/groupBy",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Increase shuffle partitions to reduce per-partition size",
            reason=(
                "Raising spark.sql.shuffle.partitions spreads the skewed stage across "
                "more tasks, reducing the data volume per partition."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Re-run and verify stage task counts and runtime distribution.",
            ],
            rollback_steps=[
                "Revert spark.sql.shuffle.partitions if job slows due to task overhead.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.sql.shuffle.partitions=400  # tune based on data volume",
                    "spark.sql.adaptive.enabled=true",
                ],
            ),
        ),
    ]


def _shuffle_spill(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="SPARK_CONFIG",
            title="Reduce per-partition size to eliminate shuffle spill",
            reason=(
                "Shuffle spill occurs when a task's partition does not fit in the "
                "executor's shuffle memory. Increasing shuffle partitions or executor "
                "memory eliminates disk spill and speeds up the shuffle phase."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run and verify 'disk bytes spilled' drops to zero in the Spark UI.",
                "Confirm job runtime improves after the shuffle partition increase.",
            ],
            rollback_steps=[
                "Revert spark.sql.shuffle.partitions if task count overhead slows the job.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.sql.shuffle.partitions=400  # raise until spill disappears",
                    "spark.executor.memory=4g  # also consider increasing executor memory",
                ],
            ),
        ),
    ]


def _running_job_data_delay(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="SPARK_CONFIG",
            title="Tune shuffle partitions and enable Adaptive Query Execution",
            reason=(
                "The job is delayed by data shape, skew, or oversized partitions in an "
                "active stage. Enabling AQE and increasing shuffle partitions lets Spark "
                "dynamically coalesce or split partitions at runtime."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Monitor the active stage in the Spark UI for reduced max task duration.",
                "Confirm AQE coalesce/skew-join plans are shown in the query plan.",
            ],
            rollback_steps=[
                "Revert spark.sql.adaptive.enabled if unexpected plan changes cause incorrect output.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.sql.adaptive.enabled=true",
                    "spark.sql.adaptive.skewJoin.enabled=true",
                    "spark.sql.shuffle.partitions=400",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="CODE",
            title="Review join keys, predicate pushdown, and pre-aggregation",
            reason=(
                "Long-running active stages are often caused by wide joins with no "
                "predicate pushdown or by groupBy on high-cardinality columns. Adding "
                "filters before joins or pre-aggregating upstream can dramatically "
                "reduce the data each stage processes."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Inspect the Spark query plan for missing filter pushdowns.",
                "Add explain() to the job locally and confirm filters are applied before shuffles.",
            ],
            rollback_steps=[
                "Revert code changes if output is incorrect.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 3),
            type="DAG",
            title="Add DAG-level size/skew guardrails before submitting the EMR step",
            reason=(
                "If this delay recurs for scheduled runs, the Airflow DAG should capture "
                "input size and partition-shape signals before EMR submission so operators "
                "can choose a larger partition count or a different run window deliberately."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Trigger the DAG in a non-production MWAA environment with the same run parameters.",
                "Confirm the DAG emits the EMR step ID and Harrier context artifact after the precheck.",
                "Verify the precheck does not block normal-sized inputs.",
            ],
            rollback_steps=[
                "Disable or revert the precheck task if it blocks known-good scheduled runs.",
            ],
            patch_hint=_dag_patch_hint(
                [
                    "Add a pre-submit task that records input size, partition count, and optional skew hints.",
                    "Pass partition or AQE overrides through dag_run.conf or task parameters instead of hard-coding them.",
                    "Keep the EMR submit task idempotent and continue uploading the Harrier context artifact.",
                ]
            ),
        ),
    ]


def _running_job_resource_delay(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="SPARK_CONFIG",
            title="Tune executor sizing and dynamic allocation limits",
            reason=(
                "The job is delayed by pending YARN containers or resource pressure. "
                "Reducing executor memory or enabling dynamic allocation can free "
                "resources for pending containers to be scheduled."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Monitor YARN pending containers in CloudWatch after the config change.",
                "Verify total executor memory * executor count fits within cluster capacity.",
            ],
            rollback_steps=[
                "Revert executor sizing and dynamic allocation settings if throughput drops.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.dynamicAllocation.enabled=true",
                    "spark.dynamicAllocation.maxExecutors=20  # cap to cluster capacity",
                    "spark.executor.memory=2g  # right-size to free container slots",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="RUNBOOK",
            title="Validate EMR cluster capacity before increasing workload concurrency",
            reason=(
                "Running multiple concurrent Spark steps on an undersized cluster can "
                "saturate YARN memory. Review running step count and cluster node count "
                "before scheduling additional workloads."
                + note
            ),
            risk="medium",
            pr_ready=False,
            validation_steps=[
                "Check EMR cluster Hardware tab for available core and task node count.",
                "Review CloudWatch YARNMemoryAvailablePercentage to confirm resource headroom.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 3),
            type="DAG",
            title="Limit DAG concurrency and add execution timeout around EMR submissions",
            reason=(
                "Resource-delay evidence can be caused by too many Airflow-triggered EMR "
                "steps competing for the same YARN capacity. DAG-level pools, max_active_runs, "
                "and execution_timeout settings can prevent overlapping runs from saturating "
                "the cluster."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Trigger two DAG runs in the MWAA test environment and confirm the second run queues or fails fast as intended.",
                "Verify the EMR step ID is still captured in the Harrier context artifact.",
                "Confirm normal single-run latency is unchanged.",
            ],
            rollback_steps=[
                "Revert the pool, max_active_runs, or timeout changes if scheduled throughput drops too far.",
            ],
            patch_hint=_dag_patch_hint(
                [
                    "Set max_active_runs=1 or route the EMR submit task through an Airflow pool scoped to the EMR cluster.",
                    "Add execution_timeout and failure callbacks that include cluster_id, step_id, and application_id.",
                    "Document the queueing behavior so operators know when a delay is orchestration-driven.",
                ]
            ),
        ),
    ]


def _running_job_db_delay(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Review JDBC query plan and add an index or rewrite the query",
            reason=(
                "The job is delayed by a long-running database query or DB wait event "
                "while a JDBC stage is active. Adding an index on the JDBC filter column "
                "or rewriting the query to avoid a sequential scan can unblock the stage."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Run EXPLAIN ANALYZE on the slow query in a read-only database session.",
                "Confirm the query uses the new index and scan rows decrease.",
                "Re-run the Spark job and verify the JDBC stage completes within expected time.",
            ],
            rollback_steps=[
                "Prepare a reviewed rollback migration to remove the index if write performance degrades.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Fix JDBC partition column, bounds, and predicate pushdown",
            reason=(
                "A single JDBC partition or missing predicate pushdown forces Spark to "
                "read the entire table from one executor, creating a DB-side bottleneck. "
                "Setting numPartitions, lowerBound, upperBound, and partitionColumn "
                "distributes the DB read across executors."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and verify multiple JDBC tasks appear in the Spark UI stage.",
                "Check DB connection pool utilisation to confirm parallelism is being used.",
            ],
            rollback_steps=[
                "Revert numPartitions to 1 if the parallel reads cause DB connection exhaustion.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 3),
            type="DAG",
            title="Add a read-only DB preflight before the Spark JDBC task",
            reason=(
                "For recurring DB-side delays, the DAG can run a bounded read-only preflight "
                "that records plan shape, stale statistics indicators, and expected input volume "
                "before submitting the EMR step. This gives the DevOps Agent a stable artifact "
                "to explain whether the delay is data, DB, or resource related."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Trigger the DAG in a test MWAA environment and confirm the preflight stores a redacted artifact.",
                "Verify the preflight uses read-only credentials and times out before the EMR submit task.",
                "Confirm Harrier still receives the EMR step context after the preflight.",
            ],
            rollback_steps=[
                "Disable the DB preflight task if it adds too much latency or the read-only connection is unavailable.",
            ],
            patch_hint=_dag_patch_hint(
                [
                    "Add a short read-only DB diagnostics task before the EMR submit task.",
                    "Store redacted plan/statistics metadata with the Airflow run context for Harrier.",
                    "Gate the preflight with dag_run.conf so emergency reruns can bypass diagnostics if approved.",
                ]
            ),
        ),
    ]


def _s3_access_denied(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="IAM",
            title="Grant S3 read/write permission to the EMR EC2 instance profile",
            reason=(
                "The Spark job received an S3 AccessDenied error. The EMR EC2 instance "
                "profile needs s3:GetObject, s3:PutObject, and s3:ListBucket on the "
                "affected bucket and prefix."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the failing job step and confirm S3 access succeeds.",
                "Run aws s3 ls <bucket>/<prefix> from the EMR primary node to verify permissions.",
            ],
            rollback_steps=[
                "Remove the added S3 statement from the instance profile policy if it grants "
                "unintended access to other resources.",
            ],
            patch_hint=PatchHint(
                file="infra/terraform/iam.tf",
                changes=[
                    'Add s3:GetObject, s3:PutObject, s3:ListBucket for the affected bucket ARN',
                    'Scope the Resource to the specific bucket and prefix, not "*"',
                ],
            ),
        ),
    ]


def _kms_access_denied(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="KMS",
            title="Grant kms:Decrypt and kms:GenerateDataKey to the EMR role",
            reason=(
                "The Spark job failed with a KMS AccessDenied error. The EMR EC2 instance "
                "profile or EMR service role must be listed in the KMS key policy as an "
                "allowed principal for kms:Decrypt and kms:GenerateDataKey."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and confirm encrypted S3 reads succeed.",
                "Use aws kms describe-key to verify the key policy lists the EMR role ARN.",
            ],
            rollback_steps=[
                "Remove the principal from the KMS key policy if the access was unintended.",
            ],
            patch_hint=PatchHint(
                file="infra/terraform/kms.tf",
                changes=[
                    "Add kms:Decrypt and kms:GenerateDataKey to the key policy for the EMR role ARN",
                ],
            ),
        ),
    ]


def _s3_path_missing(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="RUNBOOK",
            title="Verify the S3 path and confirm upstream data is present",
            reason=(
                "The Spark job referenced an S3 key or prefix that does not exist. "
                "This is often caused by a missing upstream pipeline run, a typo in the "
                "path configuration, or a lifecycle rule that deleted the data."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Run aws s3 ls <path> to confirm the key or prefix exists.",
                "Check whether the upstream job that produces this data completed successfully.",
                "Review S3 lifecycle rules to confirm the object was not expired prematurely.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="CODE",
            title="Add an existence check before reading the S3 path",
            reason=(
                "Adding a boto3 or Hadoop FileSystem.exists() check before the Spark read "
                "produces a clear error message instead of an obscure NoSuchKey exception."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run with the check in place and confirm a descriptive error is raised "
                "when the path is missing.",
            ],
            rollback_steps=[
                "Remove the check if it introduces unacceptable latency for large path trees.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 3),
            type="DAG",
            title="Add an Airflow input sensor or pre-submit S3 check",
            reason=(
                "When a missing S3 path is caused by upstream scheduling, the DAG should "
                "wait for or validate the expected prefix before submitting the EMR step. "
                "That fails earlier with a clearer orchestration error and avoids burning "
                "cluster time on a known-missing input."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Trigger the DAG with a missing test prefix and confirm it stops before EMR submission.",
                "Trigger the DAG with a valid prefix and confirm the EMR step is submitted normally.",
                "Confirm Harrier context includes the skipped or submitted step state.",
            ],
            rollback_steps=[
                "Remove the sensor or precheck task if it blocks legitimate late-arriving data.",
            ],
            patch_hint=_dag_patch_hint(
                [
                    "Add an S3 sensor or lightweight boto3 precheck before the EMR submit task.",
                    "Use dag_run.conf, Variables, or dataset scheduling for the expected S3 prefix.",
                    "Include the checked S3 path in the Harrier context artifact.",
                ]
            ),
        ),
    ]


def _dependency_missing(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DEPENDENCY",
            title="Add the missing Python or JVM dependency to the job packaging",
            reason=(
                "The Spark job raised a ModuleNotFoundError or ClassNotFoundException, "
                "indicating a Python package or JVM jar is not installed on EMR nodes. "
                "Add the dependency to the bootstrap action, requirements.txt, or --jars."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job step and confirm the import or class loads without error.",
                "Verify the dependency is present on all EMR node types (primary and core).",
            ],
            rollback_steps=[
                "Remove the added dependency from bootstrap or requirements.txt if it introduces "
                "a version conflict with existing packages.",
            ],
            patch_hint=PatchHint(
                file="requirements.txt",
                changes=[
                    "Add the missing package name and pin to a known-good version",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="DAG",
            title="Wire dependency artifacts into the DAG's EMR submit arguments",
            reason=(
                "If the dependency is packaged by orchestration rather than the Spark job "
                "repo, the Airflow DAG should pass the reviewed --py-files, --jars, or "
                "--packages artifact into the EMR step consistently for every run."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Trigger the DAG in a test MWAA environment and confirm the dependency artifact is present in the EMR step args.",
                "Re-run the failing scenario and confirm the import/class loads without error.",
            ],
            rollback_steps=[
                "Remove the added artifact reference from the DAG if it causes a version conflict.",
            ],
            patch_hint=_dag_patch_hint(
                [
                    "Add the approved dependency artifact to the EMR step's --py-files, --jars, or --packages argument.",
                    "Prefer versioned S3 artifact URIs or immutable package versions over mutable latest paths.",
                    "Keep dependency names out of Airflow Variables when they are part of reviewed release code.",
                ]
            ),
        ),
    ]


def _dependency_version_conflict(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DEPENDENCY",
            title="Pin conflicting dependency to a version compatible with the EMR runtime",
            reason=(
                "A NoSuchMethodError, AbstractMethodError, or binary incompatibility "
                "indicates conflicting jar or Python package versions. Pin the dependency "
                "to a version known to be compatible with the EMR release label and Spark version."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and confirm the error no longer appears.",
                "Run mvn dependency:tree or pip show to verify the resolved version.",
            ],
            rollback_steps=[
                "Revert the version pin if the pinned version breaks other functionality.",
            ],
            patch_hint=PatchHint(
                file="requirements.txt",
                changes=[
                    "Pin conflicting package to a version compatible with your EMR release label",
                ],
            ),
        ),
    ]


def _bad_input_data(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="CODE",
            title="Add input validation and schema enforcement before processing",
            reason=(
                "The Spark job encountered malformed records or schema mismatches in the "
                "input data. Adding schema enforcement (StructType), bad-record handling "
                "(PERMISSIVE or DROPMALFORMED mode), or an upstream data quality check "
                "prevents the job from failing on corrupt input."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job with a schema defined and PERMISSIVE mode enabled.",
                "Inspect _corrupt_record output column to identify malformed rows.",
                "Fix or quarantine the malformed input files before re-running in strict mode.",
            ],
            rollback_steps=[
                "Revert schema enforcement if it breaks backward-compatible input reading.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="RUNBOOK",
            title="Identify and quarantine malformed input files",
            reason=(
                "Malformed records often originate from a producer sending unexpected "
                "file formats or schema changes. Quarantine the bad files and fix the "
                "upstream producer before re-running."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Run a small Spark job with PERMISSIVE mode to count _corrupt_record rows.",
                "Move or rename malformed files to a quarantine prefix before re-running.",
            ],
            rollback_steps=[],
        ),
    ]


def _hdfs_full(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="CLUSTER",
            title="Free HDFS space or add core nodes before retrying",
            reason=(
                "HDFS or local node storage is full. The job cannot write intermediate "
                "shuffle data or output. Remove stale data from HDFS, or add core nodes "
                "to expand cluster storage before re-running."
                + note
            ),
            risk="medium",
            pr_ready=False,
            validation_steps=[
                "Run hdfs dfsadmin -report to check available HDFS capacity.",
                "Confirm no stale output directories are consuming space.",
                "Re-run the job and verify no 'no space left on device' errors.",
            ],
            rollback_steps=[
                "Reduce the number of core nodes back to the original count if storage is "
                "no longer needed after the job completes.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Enable aggressive shuffle cleanup to reduce HDFS pressure",
            reason=(
                "Spark retains shuffle files until the application completes by default. "
                "Enabling external shuffle service and reducing shuffle file retention "
                "can free HDFS space mid-job."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Confirm HDFS used space decreases after the job progresses past shuffle stages.",
            ],
            rollback_steps=[
                "Revert external shuffle service settings if executors lose shuffle data "
                "prematurely.",
            ],
        ),
    ]


def _db_connection_failure(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Verify database endpoint, VPC routing, and security group rules",
            reason=(
                "Spark cannot reach the database. This is often caused by an incorrect "
                "JDBC URL, a security group blocking port 5432/3306, or the EMR cluster "
                "being in a subnet without a route to the database."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Run nc -zv <db-host> <port> from the EMR primary node to test connectivity.",
                "Review the database security group inbound rules for the EMR subnet CIDR.",
                "Confirm the JDBC URL, database name, and credentials are correct.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Reduce JDBC connection concurrency to avoid database connection exhaustion",
            reason=(
                "A high numPartitions value opens one JDBC connection per Spark task. "
                "Reducing numPartitions prevents exceeding the database max_connections limit."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Monitor pg_stat_activity or SHOW STATUS LIKE 'Threads_connected' during the job.",
                "Confirm active connection count stays below max_connections.",
            ],
            rollback_steps=[
                "Increase numPartitions if the job becomes too slow with fewer partitions.",
            ],
        ),
    ]


def _db_lock_timeout(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Identify and reduce lock contention on the target table",
            reason=(
                "A lock timeout or deadlock indicates another transaction is holding a "
                "lock that the Spark JDBC operation is waiting for. Review pg_stat_activity "
                "or SHOW ENGINE INNODB STATUS to identify the blocking session."
                + note
            ),
            risk="medium",
            pr_ready=False,
            validation_steps=[
                "Run SELECT * FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                "in a read-only session to identify blockers.",
                "Re-run the Spark job during a period of low write activity.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Add JDBC retry logic and reduce write batch size",
            reason=(
                "Adding retry logic around the JDBC write and reducing spark.sql.sources.parallelPartitionDiscovery "
                "or write batch sizes reduces lock pressure on the target table."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Re-run and confirm no lock timeout errors appear in executor logs.",
            ],
            rollback_steps=[
                "Revert batch size changes if write throughput becomes unacceptably slow.",
            ],
        ),
    ]


def _db_partition_hotspot(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Fix JDBC numPartitions, partitionColumn, lowerBound, and upperBound",
            reason=(
                "Poor JDBC partitioning forces a single executor to read the entire table "
                "while others wait. Setting a numeric partitionColumn with evenly distributed "
                "bounds and an appropriate numPartitions distributes reads across executors."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run and verify the Spark UI shows multiple JDBC read tasks in the stage.",
                "Check that each task processes a similar row count.",
            ],
            rollback_steps=[
                "Revert numPartitions to 1 if the parallel reads exhaust DB connections.",
            ],
            patch_hint=PatchHint(
                file="spark-jobs/",
                changes=[
                    '.option("partitionColumn", "<numeric_id_column>")',
                    '.option("lowerBound", "1")',
                    '.option("upperBound", "<max_id>")',
                    '.option("numPartitions", "20")',
                ],
            ),
        ),
    ]


def _db_large_join_spill(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Add an index on join columns and increase work_mem for the session",
            reason=(
                "A large hash join is spilling to disk because the join does not fit in "
                "work_mem or because the DB is using a sequential scan instead of an "
                "index scan. Adding an index on the join column or increasing work_mem "
                "for the JDBC session can eliminate the spill."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Run EXPLAIN (ANALYZE, BUFFERS) on the join query and confirm index usage.",
                "Check pg_stat_activity for reduced memory pressure after the index is added.",
            ],
            rollback_steps=[
                "Prepare a reviewed rollback migration to remove the index if write performance degrades.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Push join filters into the JDBC query using a subquery or predicate",
            reason=(
                "Filtering rows before the join at the DB level reduces data transferred "
                "to Spark and decreases the join input size."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Verify the Spark plan shows predicate pushdown (PushedFilters) for the JDBC source.",
            ],
            rollback_steps=[
                "Revert filter pushdown if it changes join semantics or output correctness.",
            ],
        ),
    ]


def _db_bad_sql_plan(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Plan a statistics refresh and query rewrite to avoid sequential scans",
            reason=(
                "SQL plan evidence shows sequential scans or a nested-loop join on a "
                "large table, indicating stale statistics or a missing index. Prepare "
                "a DBA-reviewed statistics refresh or query rewrite to get a better plan."
                + note
            ),
            risk="medium",
            pr_ready=True,
            validation_steps=[
                "Validate the revised query plan in staging or against a read replica.",
                "Confirm EXPLAIN JSON no longer shows a full sequential scan for the target query.",
            ],
            rollback_steps=[
                "Revert the query rewrite or migration if the optimizer chooses a worse plan.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="DAG",
            title="Add a DAG preflight that captures the SQL plan before Spark reads",
            reason=(
                "For recurring bad-plan incidents, the Airflow DAG can collect a bounded "
                "read-only plan summary before submitting the Spark JDBC workload. The PR "
                "should only add diagnostics and gating metadata; DBA-reviewed SQL changes "
                "remain separate."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Trigger the DAG in a test MWAA environment and confirm the plan summary artifact is redacted.",
                "Verify the preflight times out quickly and does not run write statements.",
                "Confirm the Spark step still receives the same input parameters.",
            ],
            rollback_steps=[
                "Disable the plan preflight if it adds too much latency or the read-only DB connection is unavailable.",
            ],
            patch_hint=_dag_patch_hint(
                [
                    "Add a bounded read-only SQL plan preflight before the EMR submit task.",
                    "Attach the redacted plan summary to the Harrier investigation context.",
                    "Keep schema or optimizer changes in reviewed DB migration files, not in the DAG task.",
                ]
            ),
        ),
    ]


def _db_query_performance(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Identify and optimise the long-running DB query delaying the Spark stage",
            reason=(
                "A slow or active database query is delaying the Spark JDBC stage. "
                "Review pg_stat_activity for the blocking query and check the execution plan."
                + note
            ),
            risk="medium",
            pr_ready=False,
            validation_steps=[
                "Run SELECT pid, query, state, wait_event FROM pg_stat_activity "
                "WHERE state = 'active' to find the slow query.",
                "Run EXPLAIN (ANALYZE, BUFFERS) on the query in a read-only session.",
            ],
            rollback_steps=[],
        ),
    ]


def _db_missing_index(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="DB",
            title="Prepare an index migration for the JDBC filter or join column",
            reason=(
                "A sequential scan on a large table is the primary cause of JDBC read "
                "delay. A reviewed index migration on the filter or join column can let "
                "the database use an index scan instead."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Run EXPLAIN ANALYZE after index creation to confirm index usage.",
                "Verify Spark JDBC stage duration decreases on re-run.",
            ],
            rollback_steps=[
                "Prepare a reviewed rollback migration to remove the index if write performance degrades.",
            ],
            patch_hint=PatchHint(
                file="db/migrations/",
                changes=[
                    "Add a reviewed concurrent-index migration scoped to the affected table and column",
                ],
            ),
        ),
    ]


def _livy_session_failure(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="RUNBOOK",
            title="Check Livy session logs and increase session timeout",
            reason=(
                "Livy failed to create or keep alive a Spark session. This is often "
                "caused by a Spark startup failure, driver OOM, or session idle timeout."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Check /var/log/livy/livy-livy-server.out on the EMR primary node.",
                "Review the Livy session state via the Livy REST API: GET /sessions/<id>.",
                "Confirm the Spark driver is starting within the Livy session timeout.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="CLUSTER",
            title="Increase Livy session timeout and driver memory for the session",
            reason=(
                "A short livy.server.session.timeout can kill idle sessions before "
                "the Spark driver finishes initialising on large clusters."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Re-create the Livy session and confirm it stays alive through driver start.",
            ],
            rollback_steps=[
                "Revert livy.server.session.timeout to previous value if sessions linger too long.",
            ],
            patch_hint=PatchHint(
                file="conf/livy.conf",
                changes=[
                    "livy.server.session.timeout=2h  # increase from default 1h",
                ],
            ),
        ),
    ]


def _bootstrap_failure(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="RUNBOOK",
            title="Fix the failing EMR bootstrap action script",
            reason=(
                "An EMR bootstrap action exited with a non-zero code before the cluster "
                "was ready. No Spark job can run until all bootstrap actions succeed."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Check /var/log/bootstrap-actions/ on the failed node for the error.",
                "Re-run the bootstrap script manually on a test instance to reproduce the error.",
                "Fix the script and re-create the EMR cluster.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="CODE",
            title="Add error handling and idempotency to the bootstrap script",
            reason=(
                "Bootstrap scripts that fail silently or are not idempotent can leave "
                "nodes in an inconsistent state. Adding set -e, set -o pipefail, and "
                "guard conditions makes failures visible and repeatable."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-create the EMR cluster and confirm all bootstrap actions succeed.",
                "Check /var/log/bootstrap-actions/ to verify no errors are logged.",
            ],
            rollback_steps=[
                "Revert the bootstrap script if it breaks other cluster initialisation steps.",
            ],
        ),
    ]


def _cluster_capacity(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="CLUSTER",
            title="Add task nodes or reduce concurrent step count to free YARN capacity",
            reason=(
                "YARN has pending containers or insufficient cluster capacity. Adding "
                "task nodes (without HDFS) increases executor slots without expanding "
                "storage, which is the fastest way to unblock pending workloads."
                + note
            ),
            risk="medium",
            pr_ready=False,
            validation_steps=[
                "Monitor YARNMemoryAvailablePercentage in CloudWatch after node addition.",
                "Confirm pending container count drops to zero in the Spark UI.",
            ],
            rollback_steps=[
                "Remove added task nodes after the workload completes to reduce cost.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Reduce executor memory or enable dynamic allocation to fit within capacity",
            reason=(
                "Right-sizing executor memory can free container slots without adding nodes. "
                "Dynamic allocation lets Spark scale down when stages complete."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Confirm total executor memory * max executors fits within cluster YARN memory.",
                "Re-run and verify no pending containers in YARN ResourceManager UI.",
            ],
            rollback_steps=[
                "Revert executor memory if job becomes too slow due to GC pressure.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.dynamicAllocation.enabled=true",
                    "spark.executor.memory=2g  # right-size to fit within cluster capacity",
                ],
            ),
        ),
    ]


def _output_path_conflict(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="CODE",
            title="Use SaveMode.Overwrite explicitly or enforce idempotent output paths",
            reason=(
                "Spark raised an AnalysisException because the output path already exists "
                "and the default SaveMode is ErrorIfExists. Set .mode('overwrite') if "
                "re-runs should replace the output, or use a run-id or date partition "
                "in the path to guarantee uniqueness across runs."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and confirm it completes without AnalysisException.",
                "Verify the output path is unique per run when idempotent paths are used.",
            ],
            rollback_steps=[
                "Revert to ErrorIfExists mode if accidental overwrites are a concern.",
            ],
            patch_hint=PatchHint(
                file="spark-jobs/",
                changes=[
                    "df.write.mode('overwrite').parquet(output_path)",
                    "Or: output_path = f'{base_path}/{run_id}' for unique paths per run",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="RUNBOOK",
            title="Delete or archive the existing output before re-running",
            reason=(
                "If this is a one-off re-run, removing or renaming the existing output "
                "path in S3 is the fastest way to unblock the job without code changes."
                + note
            ),
            risk="medium",
            pr_ready=False,
            validation_steps=[
                "Run aws s3 rm --recursive s3://<bucket>/<path> to clear the conflicting output.",
                "Re-run the job step and confirm it succeeds.",
            ],
            rollback_steps=[
                "Restore from a backup if the deleted data was still needed.",
            ],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 3),
            type="DAG",
            title="Parameterize output paths with the Airflow run identity",
            reason=(
                "Output path conflicts often happen when a DAG reuses a static S3 prefix "
                "across manual reruns. Passing the Airflow run_id, data interval, or a "
                "business partition into the EMR step makes reruns idempotent without "
                "manual cleanup."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Trigger two DAG runs with the same logical date and confirm they resolve to the intended output prefixes.",
                "Verify downstream tasks read the chosen partition or latest-success marker correctly.",
            ],
            rollback_steps=[
                "Revert the DAG parameterization if downstream consumers require the original static prefix.",
            ],
            patch_hint=_dag_patch_hint(
                [
                    "Pass Airflow run_id, data_interval_start, or an explicit output partition into the EMR step args.",
                    "Avoid deleting existing S3 output from the DAG unless a reviewed cleanup task is explicitly approved.",
                    "Record the final output path in the Harrier context artifact.",
                ]
            ),
        ),
    ]


def _python_worker_crash(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="CODE",
            title="Add exception handling inside Python UDFs and replace with native functions",
            reason=(
                "A Python UDF raised an unhandled exception, causing the Spark executor "
                "to report a PythonException. Wrapping UDF logic in try/except with "
                "structured logging, or replacing the UDF with a native Spark SQL function, "
                "eliminates the crash and gives clearer error messages."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and confirm no PythonException appears in driver logs.",
                "Verify UDF error handling correctly propagates failures to the application.",
            ],
            rollback_steps=[
                "Revert UDF changes if output correctness is affected.",
            ],
            patch_hint=PatchHint(
                file="spark-jobs/",
                changes=[
                    "Replace UDF with F.when(), F.coalesce(), or built-in SQL functions",
                    "Or wrap UDF body: try: ... except Exception as e: return None",
                ],
            ),
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="SPARK_CONFIG",
            title="Increase task retry tolerance for transient Python worker failures",
            reason=(
                "Transient Python worker crashes can be masked by allowing Spark to retry "
                "failed tasks. Raising spark.task.maxFailures gives flaky UDFs a chance "
                "to succeed on a second attempt before the job is aborted."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run and confirm failed tasks are retried before the job is aborted.",
                "Check that retried tasks eventually succeed or the root cause is surfaced.",
            ],
            rollback_steps=[
                "Revert spark.task.maxFailures if retries mask persistent data errors.",
            ],
            patch_hint=PatchHint(
                file="conf/spark-defaults.conf",
                changes=[
                    "spark.task.maxFailures=4  # allow up to 4 retries per task",
                ],
            ),
        ),
    ]


def _metastore_error(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="RUNBOOK",
            title="Verify the table and database exist in the Glue Data Catalog",
            reason=(
                "The Spark job raised a table-not-found error against the Glue Data Catalog "
                "or Hive metastore. The target table may have been deleted, renamed, or "
                "never created. Confirm the database and table exist with the correct schema "
                "before re-running the job."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Run: aws glue get-table --database-name <db> --name <table> to confirm the table exists.",
                "Check the Glue Data Catalog in the AWS Console under the correct region.",
                "Verify the EMR cluster's IAM role has glue:GetTable and glue:GetDatabase permissions.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="CODE",
            title="Correct the table or database reference in the Spark job",
            reason=(
                "If the table name or database is incorrect in the job code, update the "
                "reference to match the actual Glue table path. Use the fully qualified "
                "name (database.table) and prefer spark.read.table() over spark.sql() "
                "for clearer error messages on catalog misses."
                + note
            ),
            risk="low",
            pr_ready=True,
            validation_steps=[
                "Re-run the job and confirm it reads the table without AnalysisException.",
                "Verify the output row count matches the source table.",
            ],
            rollback_steps=[
                "Revert the table reference change if it produces incorrect output.",
            ],
            patch_hint=PatchHint(
                file="spark-jobs/",
                changes=[
                    "spark.table('correct_db.correct_table')  # fix fully qualified name",
                    "Or: spark.read.table('catalog.database.table')  # Unity Catalog style",
                ],
            ),
        ),
    ]


def _eks_pod_runbook(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="RUNBOOK",
            title="Inspect EMR on EKS pod state before changing Spark code",
            reason=(
                "Kubernetes pod status shows the EMR on EKS failure is happening at the "
                "pod scheduling or runtime layer, not purely inside the Spark stack trace. "
                "Review the pod description, container waiting or termination reason, "
                "node pressure, and image reference before changing application logic."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Describe the affected pod in the target namespace and confirm phase, reason, restart count, and container state.",
                "Check namespace events for scheduling, eviction, or image pull messages around the job-run timestamp.",
                "Compare the pod role to the EMR Containers job-run state and driver/executor logs.",
            ],
            rollback_steps=[],
        )
    ]


SERVERLESS_WORKER_SIZING_CATEGORIES = {
    "EXECUTOR_OOM",
    "DRIVER_OOM",
    "MEMORY_OVERHEAD",
    "RUNNING_JOB_RESOURCE_DELAY",
    "CLUSTER_CAPACITY",
}

EKS_POD_RESOURCE_CATEGORIES = {
    "EKS_DRIVER_POD_FAILED",
    "EKS_EXECUTOR_POD_EVICTED",
    "EKS_POD_PENDING",
    "RUNNING_JOB_RESOURCE_DELAY",
}

EKS_IMAGE_DEPENDENCY_CATEGORIES = {
    "EKS_IMAGE_PULL_FAILURE",
    "DEPENDENCY_MISSING",
    "DEPENDENCY_VERSION_CONFLICT",
}


def _runtime_recommendations(
    findings: list[Finding],
    *,
    runtime: SparkRuntime | None,
    evidence: list[EvidenceItem],
    warnings: list[str],
) -> list[Recommendation]:
    if runtime == "emr_serverless":
        return _serverless_recommendations(findings, evidence=evidence, warnings=warnings)
    if runtime == "emr_eks":
        return _eks_recommendations(findings, evidence=evidence, warnings=warnings)
    return []


def _serverless_recommendations(
    findings: list[Finding],
    *,
    evidence: list[EvidenceItem],
    warnings: list[str],
) -> list[Recommendation]:
    recommendations: list[Recommendation] = []
    for finding in findings:
        if finding.category in SERVERLESS_WORKER_SIZING_CATEGORIES:
            recommendations.append(_serverless_worker_sizing(finding))

    anchor = findings[0] if findings else None
    if anchor is not None and _observability_needed(evidence=evidence, warnings=warnings):
        recommendations.append(_serverless_observability(anchor))

    return recommendations


def _eks_recommendations(
    findings: list[Finding],
    *,
    evidence: list[EvidenceItem],
    warnings: list[str],
) -> list[Recommendation]:
    recommendations: list[Recommendation] = []
    for finding in findings:
        if finding.category in EKS_POD_RESOURCE_CATEGORIES:
            recommendations.append(_eks_pod_template_resources(finding))
        if finding.category in EKS_IMAGE_DEPENDENCY_CATEGORIES:
            recommendations.append(_eks_image_dependency_fix(finding))

    anchor = findings[0] if findings else None
    if anchor is not None and _observability_needed(evidence=evidence, warnings=warnings):
        recommendations.append(_eks_observability(anchor))

    return recommendations


def _observability_needed(*, evidence: list[EvidenceItem], warnings: list[str]) -> bool:
    warning_text = "\n".join(warnings).lower()
    if "no s3 or cloudwatch log configuration" in warning_text:
        return True
    if "log collection skipped" in warning_text:
        return True
    if "logs permission_denied" in warning_text or "cloudwatch log discovery" in warning_text:
        return True
    return not any(item.source in {"driver_logs", "executor_logs", "controller_logs"} for item in evidence)


def _serverless_worker_sizing(finding: Finding) -> Recommendation:
    note = _evidence_note(finding)
    return Recommendation(
        recommendation_id=_runtime_rec_id(finding, "serverless-job-config"),
        type="JOB_CONFIG",
        title="Tune EMR Serverless worker sizing for the Spark job",
        reason=(
            "This finding came from an EMR Serverless runtime. Worker sizing should be "
            "reviewed in the job/application configuration instead of using EC2 or YARN "
            "capacity guidance. Tune executor memory, cores, dynamic allocation bounds, "
            "and application maximum capacity together so the job has enough headroom "
            "without over-allocating workers."
            + note
        ),
        risk="low",
        pr_ready=True,
        validation_steps=[
            "Re-submit the job in a non-production Serverless application with the proposed worker sizing.",
            "Compare WorkerMemoryUsed, WorkerMemoryAllocated, WorkerCpuUsed, and WorkerCpuAllocated for the retry.",
            "Confirm job duration improves and no executor OOM or pending-worker evidence remains.",
        ],
        rollback_steps=[
            "Revert the Serverless job configuration to the previous executor memory, cores, and dynamic allocation values.",
            "Re-submit with the prior settings if cost or runtime regresses.",
        ],
        patch_hint=PatchHint(
            file="emr-serverless/job-config.json",
            changes=[
                "Set spark.executor.memory and spark.executor.cores to match the selected Serverless worker shape.",
                "Set spark.dynamicAllocation.enabled=true with reviewed minExecutors and maxExecutors bounds.",
                "Raise application maximumCapacity only after validating expected concurrency and cost.",
            ],
        ),
    )


def _serverless_observability(finding: Finding) -> Recommendation:
    note = _evidence_note(finding)
    return Recommendation(
        recommendation_id=_runtime_rec_id(finding, "serverless-observability"),
        type="OBSERVABILITY",
        title="Enable EMR Serverless S3 and CloudWatch log collection",
        reason=(
            "Harrier had limited runtime evidence for this EMR Serverless job. Configure "
            "both S3 log archival and CloudWatch Logs so future investigations can read "
            "driver and executor evidence without relying only on job state."
            + note
        ),
        risk="low",
        pr_ready=True,
        validation_steps=[
            "Submit a small Serverless job and confirm driver and executor logs appear in the configured S3 prefix.",
            "Confirm the CloudWatch log group receives streams for the job run and attempt.",
            "Re-run Harrier and verify the previous log-collection warning is gone.",
        ],
        rollback_steps=[
            "Revert the monitoring configuration patch if the log destination is wrong.",
            "Retain already-written logs according to the team's retention policy.",
        ],
        patch_hint=PatchHint(
            file="emr-serverless/monitoring-config.json",
            changes=[
                "Add monitoringConfiguration.s3MonitoringConfiguration.logUri for the application or job run.",
                "Enable monitoringConfiguration.cloudWatchLoggingConfiguration with a reviewed logGroupName.",
                "Set a stable logStreamNamePrefix that includes environment and workload identifiers.",
            ],
        ),
    )


def _eks_pod_template_resources(finding: Finding) -> Recommendation:
    note = _evidence_note(finding)
    return Recommendation(
        recommendation_id=_runtime_rec_id(finding, "eks-pod-template-resources"),
        type="KUBERNETES",
        title="Tune EMR on EKS pod template resources and scheduling constraints",
        reason=(
            "Kubernetes evidence indicates the Spark pod failed, was evicted, or stayed "
            "pending. Review the EMR on EKS pod template, resource requests and limits, "
            "node selectors, tolerations, and namespace quota before changing Spark logic."
            + note
        ),
        risk="medium",
        pr_ready=True,
        validation_steps=[
            "Submit the job to a non-production virtual cluster using the updated pod template.",
            "Confirm driver and executor pods move to Running without Unschedulable, Evicted, or OOMKilled reasons.",
            "Check namespace ResourceQuota and node allocatable CPU/memory before increasing executor counts.",
        ],
        rollback_steps=[
            "Revert the pod template resource, selector, and toleration changes.",
            "Submit the job with the previous pod template to confirm the behavior returns to the baseline.",
        ],
        patch_hint=PatchHint(
            file="emr-eks/pod-template.yaml",
            changes=[
                "Set driver and executor resources.requests to values the target node group can schedule.",
                "Set resources.limits with headroom for Spark memory overhead and Python/native memory.",
                "Avoid overly narrow nodeSelector, affinity, or toleration settings unless the node group is dedicated.",
            ],
        ),
    )


def _eks_image_dependency_fix(finding: Finding) -> Recommendation:
    note = _evidence_note(finding)
    return Recommendation(
        recommendation_id=_runtime_rec_id(finding, "eks-image-dependencies"),
        type="KUBERNETES",
        title="Fix the EMR on EKS image or bundled dependencies",
        reason=(
            "The finding points to an EMR on EKS container image or dependency problem. "
            "Pin the EMR base image, verify the repository/tag is readable by the cluster, "
            "and package Python or JVM dependencies into the image or Spark submit assets."
            + note
        ),
        risk="medium",
        pr_ready=True,
        validation_steps=[
            "Build the image in CI and verify the exact tag can be pulled from the target ECR registry.",
            "Run a non-production EMR on EKS job with the new image and confirm the driver imports the required dependencies.",
            "Check Kubernetes pod status for ImagePullBackOff, ErrImagePull, and dependency stack traces.",
        ],
        rollback_steps=[
            "Revert the image tag and dependency changes to the last known-good image.",
            "Re-submit a small smoke job with the previous image to confirm rollback health.",
        ],
        patch_hint=PatchHint(
            file="emr-eks/Dockerfile",
            changes=[
                "Pin the FROM image to the reviewed EMR release label image tag.",
                "Install required Python wheels or JVM jars during image build instead of relying on mutable runtime downloads.",
                "Update the EMR on EKS job configuration to reference the immutable image digest or release tag.",
            ],
        ),
    )


def _eks_observability(finding: Finding) -> Recommendation:
    note = _evidence_note(finding)
    return Recommendation(
        recommendation_id=_runtime_rec_id(finding, "eks-observability"),
        type="OBSERVABILITY",
        title="Enable EMR on EKS S3 and CloudWatch log destinations",
        reason=(
            "Harrier had limited runtime logs for this EMR on EKS job. Configure S3 and "
            "CloudWatch monitoring on the job run so submitter, driver pod, and executor "
            "pod logs are available for future investigations."
            + note
        ),
        risk="low",
        pr_ready=True,
        validation_steps=[
            "Submit a small EMR on EKS job and confirm submitter, driver, and executor logs appear in S3.",
            "Confirm CloudWatch log streams are created under the expected virtual-cluster and job-run prefix.",
            "Re-run Harrier and verify it discovers driver and executor evidence without Kubernetes-only fallback.",
        ],
        rollback_steps=[
            "Revert the monitoring configuration patch if log destinations or retention settings are incorrect.",
            "Keep previously written logs under the team's retention policy.",
        ],
        patch_hint=PatchHint(
            file="emr-eks/job-monitoring-config.json",
            changes=[
                "Set monitoringConfiguration.s3MonitoringConfiguration.logUri for the EMR on EKS job run.",
                "Set monitoringConfiguration.cloudWatchMonitoringConfiguration.logGroupName and logStreamNamePrefix.",
                "Keep persistentAppUI enabled for failed-job debugging when allowed by retention policy.",
            ],
        ),
    )


def _unknown(finding: Finding) -> list[Recommendation]:
    note = _evidence_note(finding)
    return [
        Recommendation(
            recommendation_id=_rec_id(finding, 1),
            type="RUNBOOK",
            title="Collect additional evidence before acting",
            reason=(
                "No known Harrier failure pattern matched the available evidence. "
                "Gather driver logs, executor logs, CloudWatch metrics, and YARN application "
                "state to narrow down the root cause before making any changes."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Export investigation context and run harrier_start_emr_investigation with "
                "a step_id and time_window to collect structured evidence.",
                "Check EMR step failure reason in the AWS console.",
            ],
            rollback_steps=[],
        ),
        Recommendation(
            recommendation_id=_rec_id(finding, 2),
            type="RUNBOOK",
            title="Archive the unknown finding if it recurs",
            reason=(
                "If this failure appears again with the same log, metric, DB, IAM, or "
                "deploy-mode signal, archive the redacted report as a known issue and "
                "promote the stable signal into Harrier's deterministic rule system. "
                "Keep this as a human-reviewed workflow; UNKNOWN findings must not "
                "produce PR-ready changes until a specific category is proven."
                + note
            ),
            risk="low",
            pr_ready=False,
            validation_steps=[
                "Create a KB draft with scripts/archive_known_issue.py create --title '<issue title>' --source-report <report.json>.",
                "Identify the smallest stable signal that distinguishes this failure from existing categories.",
                "Add a classifier rule, recommendation factory, MCP unit test, demo scenario, and expected findings before marking the KB entry promoted.",
            ],
            rollback_steps=[],
        ),
    ]


# ---------------------------------------------------------------------------
# Dispatch table
# ---------------------------------------------------------------------------

_FACTORIES: dict[str, object] = {
    "EXECUTOR_OOM": _executor_oom,
    "DRIVER_OOM": _driver_oom,
    "MEMORY_OVERHEAD": _memory_overhead,
    "EXECUTOR_LOST": _executor_lost,
    "DATA_SKEW": _data_skew,
    "SHUFFLE_SPILL": _shuffle_spill,
    "RUNNING_JOB_DATA_DELAY": _running_job_data_delay,
    "RUNNING_JOB_RESOURCE_DELAY": _running_job_resource_delay,
    "RUNNING_JOB_DB_DELAY": _running_job_db_delay,
    "S3_ACCESS_DENIED": _s3_access_denied,
    "KMS_ACCESS_DENIED": _kms_access_denied,
    "S3_PATH_MISSING": _s3_path_missing,
    "DEPENDENCY_MISSING": _dependency_missing,
    "DEPENDENCY_VERSION_CONFLICT": _dependency_version_conflict,
    "BAD_INPUT_DATA": _bad_input_data,
    "HDFS_FULL": _hdfs_full,
    "DB_CONNECTION_FAILURE": _db_connection_failure,
    "DB_LOCK_TIMEOUT": _db_lock_timeout,
    "DB_PARTITION_HOTSPOT": _db_partition_hotspot,
    "DB_LARGE_JOIN_SPILL": _db_large_join_spill,
    "DB_BAD_SQL_PLAN": _db_bad_sql_plan,
    "DB_QUERY_PERFORMANCE": _db_query_performance,
    "DB_MISSING_INDEX": _db_missing_index,
    "LIVY_SESSION_FAILURE": _livy_session_failure,
    "BOOTSTRAP_FAILURE": _bootstrap_failure,
    "CLUSTER_CAPACITY": _cluster_capacity,
    "OUTPUT_PATH_CONFLICT": _output_path_conflict,
    "PYTHON_WORKER_CRASH": _python_worker_crash,
    "METASTORE_ERROR": _metastore_error,
    "EKS_DRIVER_POD_FAILED": _eks_pod_runbook,
    "EKS_EXECUTOR_POD_EVICTED": _eks_pod_runbook,
    "EKS_POD_PENDING": _eks_pod_runbook,
    "EKS_IMAGE_PULL_FAILURE": _eks_pod_runbook,
    "UNKNOWN": _unknown,
}
