# Harrier EMR MCP Task Plan

Use this file to implement the MCP repo one slice at a time. Keep each slice independently testable.

## Slice 0: Bootstrap MCP Repo

Status: Done

Tasks:

- [x] Create Python package skeleton under `mcp-server/`.
- [x] Add top-level docs folder.
- [x] Add MCP tool module placeholders.
- [x] Add analyzer, recommendation, model, storage, GitHub, Bedrock, and safety package folders.
- [x] Add ECS/API Gateway deployment Terraform placeholders.
- [x] Add local run and smoke test scripts.
- [x] Add initial unit test.
- [x] Confirm no demo infra, jobs, sample data, expected findings, or validation harness live in this repo.

Done when:

- [x] Repo has an initial commit on `main`.
- [x] Repo has `PROGRESS.md` and `TASKS.md`.
- [x] Local working tree is clean.

## Slice 1: MCP Server With Static Tools

Status: Done

Goal: expose production MCP tools with typed validation and static responses.

Tasks:

- [x] Choose Python MCP framework/server package for Streamable HTTP.
- [x] Replace direct placeholder function registry with real MCP server registration.
- [x] Expose only production tools:
  - [x] `harrier_start_emr_investigation`
  - [x] `harrier_get_investigation_report`
  - [x] `harrier_get_evidence`
  - [x] `harrier_prepare_pr`
- [x] Keep demo scenario commands out of the MCP tool list.
- [x] Add Pydantic request/response models for each tool.
- [x] Add static/mock response fixtures.
- [x] Add tests for successful validation.
- [x] Add tests for invalid payloads.
- [x] Add tests proving demo tools are absent.
- [x] Update `docs/mcp-tool-contracts.md`.
- [x] Update `scripts/local-run.sh` to run the actual MCP server.

Done when:

- [x] MCP server runs locally.
- [x] Static tool responses are returned through the MCP server path.
- [x] Tests pass with `python3 -m pytest`.
- [x] `PROGRESS.md` is updated.

## Slice 4: EMR Collector

Status: Done

Goal: collect EMR cluster and step metadata.

Tasks:

- [x] Create `harrier_mcp/analyzers/emr_collector.py`.
- [x] Add boto3 EMR client factory that accepts region.
- [x] Implement `get_cluster_details(account_id, region, cluster_id)`.
- [x] Implement `get_step_details(account_id, region, cluster_id, step_id)`.
- [x] Implement `list_recent_steps(account_id, region, cluster_id)`.
- [x] Extract cluster ID, name, status, release label, applications, log URI, and instance summary.
- [x] Extract step status, action on failure, timestamps, and failure details.
- [x] Extract running step/application state for jobs that have not failed yet.
- [x] Identify the active Spark application for a running EMR step where possible.
- [x] Extract or infer Spark deploy mode from EMR step args and Spark submit configuration.
- [x] Preserve deploy mode as `client`, `cluster`, or `unknown` in investigation metadata.
- [x] Add warning model for missing step ID.
- [x] Add permission warning handling.
- [x] Add not-found handling for missing cluster.
- [x] Add botocore Stubber tests for success path.
- [x] Add tests for missing step.
- [x] Add tests for permission failure.

Done when:

- [x] Collector returns typed evidence/metadata.
- [x] Collector failure does not crash unrelated investigation flow.
- [x] Tests pass.

## Slice 4A: Running Job Delay Classifier

Status: Done

Goal: classify still-running jobs before they fail.

Tasks:

- [x] Add normalized running-job diagnostic signal model.
- [x] Add `job_state` aware analysis path.
- [x] Detect data-delay signals such as skew, spill, long-tail tasks, and oversized partitions.
- [x] Detect resource-delay signals such as pending containers, low YARN memory, executor churn, and unhealthy nodes.
- [x] Detect DB-delay signals such as active JDBC stage, long-running DB query, wait event, and bad plan summary.
- [x] Return evidence summaries and recommendations without requiring a terminal failure.
- [x] Add unit tests for data, resource, DB, evidence-gap, and validation paths.

Done when:

- [x] `harrier_start_emr_investigation` can return `RUNNING_JOB_DATA_DELAY`.
- [x] `harrier_start_emr_investigation` can return `RUNNING_JOB_RESOURCE_DELAY`.
- [x] `harrier_start_emr_investigation` can return `RUNNING_JOB_DB_DELAY`.
- [x] Tests pass.

## Slice 5: S3 Log Collector

Status: Done

Goal: locate and sample EMR logs from S3 safely.

Tasks:

- [x] Create `harrier_mcp/analyzers/s3_log_collector.py`.
- [x] Parse `s3://bucket/prefix` log URIs.
- [x] List objects under cluster log prefix with pagination.
- [x] Identify step logs.
- [x] Identify controller logs.
- [x] Identify driver logs in Spark cluster deploy mode.
- [x] Identify driver logs in Spark client deploy mode.
- [x] Identify executor/container logs where possible.
- [x] Use deploy mode to choose driver log search order.
- [x] Infer deploy mode from log layout when input and step metadata are inconclusive.
- [x] Emit warning when deploy mode is unknown or ambiguous.
- [x] Support `.gz` log excerpts.
- [x] Read bounded byte ranges only.
- [x] Search for classifier-relevant patterns.
- [x] Redact secrets before evidence is stored.
- [x] Flag suspected prompt-injection text.
- [x] Add tests for normal log discovery.
- [x] Add tests for missing logs.
- [x] Add tests for client-mode driver log discovery.
- [x] Add tests for cluster-mode driver log discovery.
- [x] Add tests proving large logs are not fully loaded.
- [x] Add tests for redaction.
- [x] Add tests for prompt-injection flagging.

Done when:

- [x] Structured log evidence is returned with bounded excerpts.
- [x] No raw unbounded logs are stored or sent downstream.
- [x] Tests pass.

## Slice 6: Pattern Classifier

Status: Done

Goal: classify common EMR/Spark failures from structured evidence.

Tasks:

- [x] Create `harrier_mcp/analyzers/log_classifier.py`.
- [x] Define canonical finding categories.
- [x] Add rules for S3 AccessDenied.
- [x] Add rules for KMS AccessDenied.
- [x] Add rules for S3 path missing.
- [x] Add rules for driver OOM.
- [x] Add rules for executor OOM.
- [x] Add rules for YARN memory overhead.
- [x] Add rules for executor lost.
- [x] Add rules for dependency missing.
- [x] Add rules for dependency version conflict.
- [x] Add rules for HDFS full.
- [x] Add rules for JDBC failure.
- [x] Add rules for database lock timeout.
- [x] Add rules for JDBC partition hotspot.
- [x] Add rules for large join spill.
- [x] Add rules for bad SQL plan.
- [x] Add rules for missing index.
- [x] Add rules for Livy failure.
- [x] Add rules for bad input data.
- [x] Add rules for long-running data delay.
- [x] Add rules for long-running resource delay.
- [x] Add rules for long-running DB delay.
- [x] Add `UNKNOWN` fallback.
- [x] Add fixture tests for every category.
- [x] Add confidence scoring tests.

Done when:

- [x] Each fixture produces the expected finding category.
- [x] Findings include severity, confidence, summary, evidence IDs, and affected component where known.
- [x] Tests pass.

## Slice 7: CloudWatch Metrics Collector

Status: Done

Goal: collect EMR metrics around the failure window.

Tasks:

- [x] Create `harrier_mcp/analyzers/cloudwatch_metrics.py`.
- [x] Query CloudWatch metrics for the requested time window.
- [x] Honor five-minute EMR metric datapoint resolution.
- [x] Summarize metric trends.
- [x] Detect missing metrics.
- [x] Add derived flag `cluster_idle`.
- [x] Add derived flag `high_yarn_memory_possible`.
- [x] Add derived flag `hdfs_pressure_possible`.
- [x] Add derived flag `node_health_issue_possible`.
- [x] Add derived flag `pending_containers_possible`.
- [x] Add derived flag `running_job_resource_pressure_possible`.
- [x] Add derived flag `running_job_data_delay_possible`.
- [x] Correlate metrics windows with log timestamps where possible.
- [x] Add botocore Stubber tests.
- [x] Add missing metrics tests.

Done when:

- [x] Missing metrics produce warnings, not investigation failure.
- [x] Metric evidence is typed and bounded.
- [x] Tests pass.

## Slice 8: Recommendation Engine V1

Status: Done

Goal: generate rule-based recommendations before AI.

Tasks:

- [x] Create `harrier_mcp/recommendations/engine.py`.
- [x] Map each finding category to one or more recommendations.
- [x] Add recommendation type.
- [x] Add reason.
- [x] Add evidence ID references.
- [x] Add risk level.
- [x] Add validation steps.
- [x] Add rollback steps.
- [x] Add PR readiness flag.
- [x] Add patch hint where safe.
- [x] Block recommendations that directly mutate production.
- [x] Add tests for each major finding category.
- [x] Add tests for validation and rollback presence.

Done when:

- [x] Every supported finding can produce a safe recommendation.
- [x] Long-running jobs get recommendations without requiring a terminal failure.
- [x] No recommendation applies changes directly.
- [x] Tests pass.

## Slice 9: End-To-End MCP Investigation, No PR

Status: Done

Goal: wire collectors, classifier, and recommendations into the investigation flow.

Tasks:

- [x] Update `harrier_start_emr_investigation` to validate input.
- [x] Accept optional `deploy_mode` and pass it through to collectors.
- [x] Call EMR collector.
- [x] Derive log URI.
- [x] Call S3 log collector.
- [x] Call CloudWatch metrics collector.
- [x] Preserve `job_state` and analyze running jobs without requiring a failed step.
- [x] Call log classifier.
- [x] Call recommendation engine.
- [x] Store investigation and report in local storage first.
- [x] Update `harrier_get_investigation_report` to read local storage.
- [x] Update `harrier_get_evidence` to read local storage.
- [x] Add partial failure warnings.
- [x] Add mocked integration tests.
- [x] Update `examples/report-sample.json`.

Done when:

- [x] A mocked EMR incident returns evidence, root cause, and recommendations.
- [x] Partial collector failure returns warnings.
- [x] Tests pass.

## Slice 11: PR Preview Generator

Status: Done

Goal: generate patch plans without creating PRs.

Tasks:

- [x] Implement PR preview generation in `harrier_mcp/github/pr_generator.py`.
- [x] Load investigation report.
- [x] Select recommendation IDs.
- [x] Generate branch name.
- [x] Generate files-to-change list.
- [x] Generate diff summary.
- [x] Generate PR title.
- [x] Generate PR body.
- [x] Include evidence IDs.
- [x] Include validation steps.
- [x] Include rollback steps.
- [x] Support Airflow/MWAA DAG recommendations as first-class PR-ready patch hints.
- [x] Include DAG-specific guidance in generated patch plans.
- [x] Ensure plaintext secrets are never included.
- [x] Add tests for dry run output.
- [x] Add tests for secret redaction.
- [x] Update `examples/pr-preview-sample.json`.

Done when:

- [x] `harrier_prepare_pr` with `dry_run=true` returns a complete preview.
- [x] No GitHub API calls are made for dry run.
- [x] Tests pass.

## Slice 12: GitHub PR Creator

Status: Implemented

Goal: create a real PR in an approved target repository.

Tasks:

- [x] Add GitHub client abstraction.
- [x] Add repository allowlist configuration.
- [x] Require `allow_pr_creation=true`.
- [x] Create branch from base branch.
- [x] Create or update generated report file under `docs/harrier/`.
- [x] Optionally update safe config/dependency files from patch hints.
- [x] Commit changes.
- [x] Create pull request.
- [x] Return PR URL.
- [x] Never merge PRs.
- [x] Never add plaintext secrets.
- [x] Add mocked GitHub API tests.
- [x] Add blocked repository tests.

Done when:

- [x] PR creation is blocked unless explicitly enabled and allowlisted.
- [x] Mocked GitHub tests pass.

## Slice 13: DevOps Agent Integration Docs And Skill

Status: Implemented

Goal: document how to register and use Harrier MCP with AWS DevOps Agent.

Tasks:

- [x] Complete `skills/harrier-emr-troubleshooting.md`.
- [x] Complete `docs/devops-agent-integration.md`.
- [x] Document Streamable HTTP requirement.
- [x] Document auth options: SigV4, API key/token, OAuth 2.0.
- [x] Document ECS Fargate deployment shape.
- [x] Document Agent Space setup.
- [x] Document tool enablement.
- [x] Document read-only vs write-capable tool allowlisting.
- [x] Document no standalone Harrier UI.
- [x] Link to demo repo for demo flow.
- [x] Document prompt-injection handling.
- [x] Document secret redaction and secret-injection prevention.

Done when:

- [x] A new engineer can register the deployed MCP server from docs alone.
- [x] Docs do not embed demo assets.

## Slice 15: Code Analyzer

Status: Done

Goal: use repository context in diagnosis.

Tasks:

- [x] Create `harrier_mcp/analyzers/code_analyzer.py`.
- [x] Use GitHub client abstraction (FileReader protocol; RestGitHubClient satisfies it via duck typing).
- [x] Fetch configured Spark job files.
- [x] Fetch `requirements.txt`.
- [x] Fetch `pyproject.toml`.
- [x] Fetch `pom.xml` or `build.gradle` if present.
- [x] Map stack trace file/line where possible.
- [x] Detect `collect()`.
- [x] Detect `toPandas()`.
- [x] Detect partitioning, repartition/coalesce, broadcast, join, and JDBC options that can explain a running-job data delay.
- [x] Detect missing dependency from log findings.
- [x] Return code evidence.
- [x] Return code recommendations.
- [x] Add mocked GitHub response tests.

Done when:

- [x] Code analyzer never modifies code directly.
- [x] Findings can enrich recommendations with code evidence.
- [x] Tests pass.

## Slice 16: IAM Analyzer

Status: Done

Goal: recommend least-privilege IAM/KMS fixes without applying changes.

Tasks:

- [x] Create `harrier_mcp/analyzers/iam_analyzer.py`.
- [x] Parse S3 AccessDenied evidence.
- [x] Parse KMS AccessDenied evidence.
- [x] Extract bucket, prefix, key, and ARN where possible.
- [x] Identify likely EMR EC2 instance profile or runtime role.
- [x] Generate least-privilege policy recommendation JSON.
- [x] Include reason, risk, validation, and rollback.
- [x] Ensure no policy is applied.
- [x] Add S3 tests.
- [x] Add KMS tests.

Done when:

- [x] IAM analyzer returns recommendation snippets only.
- [x] Tests pass.

## Slice 17: DB Analyzer

Status: Done

Goal: provide read-only PostgreSQL diagnostics.

Tasks:

- [x] Create `harrier_mcp/analyzers/db_analyzer.py`.
- [x] Add database connection config/Secrets Manager abstraction.
- [x] Test connectivity read-only.
- [x] Query `pg_stat_activity`.
- [x] Detect waiting queries.
- [x] Detect lock signals.
- [x] Detect JDBC partition hotspots where Spark reads/writes large DB chunks with poor partitioning.
- [x] Detect large join / spill / missing index indicators from read-only DB diagnostics.
- [x] Detect failed or inefficient SQL plans from read-only plan evidence.
- [x] Detect long-running active DB queries that explain a still-running Spark/JDBC stage.
- [x] Support safe `EXPLAIN` diagnostics for configured demo queries.
- [x] Inspect table and index metadata read-only.
- [x] Map DB diagnostics to finding categories:
  - [x] `DB_CONNECTION_FAILURE`
  - [x] `DB_LOCK_TIMEOUT`
  - [x] `DB_PARTITION_HOTSPOT`
  - [x] `DB_LARGE_JOIN_SPILL`
  - [x] `DB_BAD_SQL_PLAN` (via EXPLAIN nested-loop / row-estimate detection)
  - [x] `DB_QUERY_PERFORMANCE`
  - [x] `DB_MISSING_INDEX`
- [x] Map JDBC errors to likely DB causes (via log_evidence correlation).
- [x] Redact credential material.
- [x] Block writes, schema changes, session kills, and data changes.
- [x] Generate PR-ready recommendation hints for SQL migrations.
- [x] Generate PR-ready recommendation hints for Spark JDBC partitioning changes.
- [x] Generate PR-ready recommendation hints for SQL query rewrites or statistics refresh guidance.
- [x] Include rollback SQL guidance where a SQL migration is suggested.
- [x] Add mocked DB connection tests.

Done when:

- [x] DB analyzer performs read-only diagnostics only.
- [x] DB partition and large-join scenarios can produce DB recommendations.
- [x] Tests pass.

## Slice 18: Bedrock Reasoning Layer

Status: Done

Goal: use Bedrock only after deterministic evidence collection.

Tasks:

- [x] Create `harrier_mcp/bedrock/reasoning.py`.
- [x] Accept structured investigation report as input.
- [x] Mark evidence excerpts as untrusted.
- [x] Send structured evidence only.
- [x] Do not send raw logs.
- [x] Do not send unredacted secrets.
- [x] Request strict JSON output.
- [x] Validate output against Pydantic models.
- [x] Reject output that proposes direct production changes.
- [x] Reject output that injects plaintext secrets.
- [x] Preserve evidence IDs.
- [x] Fallback to rule-based report on failure.
- [x] Add mocked Bedrock response tests.
- [x] Add prompt-injection evidence tests.

Done when:

- [x] Bedrock can improve wording without changing facts unsafely.
- [x] Invalid or unsafe Bedrock output is ignored.
- [x] Tests pass.

## Slice 21: Runtime-Aware Input Model

Status: Done

Goal: make investigation requests explicitly distinguish EMR on EC2, EMR Serverless, and EMR on EKS targets without breaking existing EC2 callers.

Tasks:

- [x] Add `runtime` with `emr_ec2`, `emr_serverless`, and `emr_eks`.
- [x] Add typed target models:
  - [x] EC2: `cluster_id`, `step_id`, `yarn_application_id`.
  - [x] Serverless: `serverless_application_id`, `job_run_id`, `attempt`.
  - [x] EKS: `virtual_cluster_id`, `job_run_id`, optional `eks_cluster_name`, `namespace`.
- [x] Preserve the existing flat EC2 request shape.
- [x] Preserve deprecated EC2 `application_id` as an alias for `yarn_application_id`.
- [x] Normalize EC2 target values back into the flat fields used by the current collectors.
- [x] Reject EC2-only fields for Serverless and EKS requests.
- [x] Reject mismatched target shapes for each runtime.
- [x] Keep non-EC2 requests from flowing into EC2 collectors until runtime providers are implemented.
- [x] Add validation tests for all runtime target shapes.

Done when:

- [x] Existing EC2 tests pass unchanged.
- [x] New validation tests reject wrong target fields for each runtime.
- [x] MCP tool accepts either legacy EC2 fields or the new `runtime`/`target` shape.

## Slice 22: Runtime Provider Interface

Status: Done

Goal: route runtime-specific evidence collection through a provider boundary while preserving existing EMR on EC2 behavior.

Tasks:

- [x] Add `harrier_mcp.runtimes` package.
- [x] Add `RuntimeProvider` protocol with:
  - [x] `collect_job_metadata`
  - [x] `build_timeline`
  - [x] `collect_logs`
  - [x] `collect_metrics`
- [x] Add normalized runtime collection result models for metadata, logs, metrics, and combined evidence.
- [x] Add `RuntimeRouter`.
- [x] Add `EmrEc2Provider` wrapping the existing EMR, S3 log, and CloudWatch collectors.
- [x] Add pending providers for runtimes whose collectors are not implemented yet so validated targets do not flow into EC2 collectors.
- [x] Wire `harrier_start_emr_investigation` through the runtime router.
- [x] Keep code analyzer, DB analyzer, classifier, recommendations, Bedrock, report storage, and response formatting outside runtime providers.
- [x] Add provider/router tests.

Done when:

- [x] Existing EC2 investigation tests pass unchanged.
- [x] Provider tests prove EC2 metadata/log/metric behavior is preserved behind `EmrEc2Provider`.
- [x] Non-EC2 runtimes route to pending providers until their collectors are implemented.
- [x] Tests and lint pass.

## Slice 23: Generic Log Collection Layer

Status: Done

Goal: separate log location/layout discovery from bounded log scanning so EMR on EC2, EMR Serverless, and EMR on EKS can share evidence extraction.

Tasks:

- [x] Add shared log scanner for pattern matching, redaction, evidence IDs, and prompt-injection detection.
- [x] Update existing S3 log collector to use the shared scanner.
- [x] Add `LogSource` model with runtime, backend, role, source URI, S3 fields, CloudWatch fields, and metadata.
- [x] Add log-layout strategies:
  - [x] `EmrEc2LogLayout`
  - [x] `EmrServerlessLogLayout`
  - [x] `EmrEksLogLayout`
- [x] Update the EC2 S3 collector to get object role classification from `EmrEc2LogLayout`.
- [x] Add bounded CloudWatch Logs collector using `GetLogEvents`.
- [x] Reuse the shared scanner for CloudWatch log evidence.
- [x] Add Serverless S3 and CloudWatch layout tests.
- [x] Add EKS S3 and CloudWatch layout tests.
- [x] Add CloudWatch Logs collector tests for bounded reads, pattern evidence, prompt-injection warnings, and recoverable AWS errors.

Done when:

- [x] Existing EC2 S3 log collector tests pass unchanged.
- [x] Serverless/EKS log-layout tests pass without AWS calls.
- [x] CloudWatch Logs collector reads bounded streams and emits the same evidence categories as S3 logs.
- [x] Tests and lint pass.

## Slice 24: EMR Serverless Metadata and Logs Provider

Status: Done

Goal: replace the pending EMR Serverless runtime provider with real metadata, timeline, S3 log, and CloudWatch Logs evidence collection while leaving metric collection for the next slice.

Tasks:

- [x] Add `EmrServerlessCollector` using `emr-serverless` APIs:
  - [x] `GetApplication`
  - [x] `GetJobRun`
  - [x] `ListJobRunAttempts`
- [x] Normalize Serverless application, job run, monitoring, retry-attempt, job-state, and recoverable warning models.
- [x] Add `EmrServerlessProvider` behind `RuntimeRouter`.
- [x] Build Serverless timeline events from application and job-run timestamps.
- [x] Resolve Serverless monitoring configuration from job-run overrides with application-level fallback.
- [x] Add a generic S3 `LogSource` collector for runtime layout outputs.
- [x] Discover Serverless S3 log objects through `EmrServerlessLogLayout`.
- [x] Discover Serverless CloudWatch log streams from configured log group and stream prefix.
- [x] Scan bounded Serverless driver/executor log excerpts through the shared log scanner.
- [x] Keep EMR on EKS routed to the pending provider until Slice 26 replaces it with real collection.
- [x] Return an explicit Slice 25 warning when Serverless metrics are requested.
- [x] Add stubbed collector, generic S3 log-source, router, and end-to-end Serverless provider tests.

Done when:

- [x] Serverless investigations no longer call EC2 collectors.
- [x] Serverless S3 and CloudWatch log evidence feeds the existing classifier.
- [x] EKS returned a pending-provider warning until Slice 26 replaced it with real collection.
- [x] Existing EC2 behavior remains preserved.
- [x] Tests and lint pass.

## Slice 25: EMR Serverless CloudWatch Metrics

Status: Done

Goal: add EMR Serverless CloudWatch metric evidence for time-window investigations and map it into Harrier's existing running-job resource/data-delay classifier path.

Tasks:

- [x] Add `EmrServerlessMetricsCollector`.
- [x] Query `AWS/EMRServerless` metrics at one-minute resolution.
- [x] Use current Serverless dimensions:
  - [x] Application metrics: `ApplicationId`, `ApplicationName`.
  - [x] Worker metrics: `ApplicationId`, `ApplicationName`, `WorkerType`, `CapacityAllocationType`.
  - [x] Job worker metrics: `JobId`, `JobName`, `ApplicationId`, `ApplicationName`, `WorkerType`, `CapacityAllocationType`.
- [x] Normalize non-ASCII or missing application/job names to `[Unspecified]`.
- [x] Collect bounded datapoints for:
  - [x] `RunningJobs`
  - [x] `PendingCreationWorkerCount`
  - [x] `WorkerCpuAllocated`
  - [x] `WorkerCpuUsed`
  - [x] `WorkerMemoryAllocated`
  - [x] `WorkerMemoryUsed`
  - [x] `WorkerEphemeralStorageAllocated`
  - [x] `WorkerEphemeralStorageUsed`
  - [x] `WorkerStorageReadBytes`
  - [x] `WorkerStorageWriteBytes`
- [x] Derive Serverless resource-pressure flags from pending workers and CPU/memory/storage saturation.
- [x] Derive Serverless data-delay evidence when the job is active without obvious CloudWatch resource pressure.
- [x] Correlate Serverless metric windows with log timestamps.
- [x] Treat missing metrics, invalid windows, and CloudWatch permission failures as recoverable warnings.
- [x] Wire Serverless metric collection into `EmrServerlessProvider`.
- [x] Remove the Slice 25 deferred-metrics warning.
- [x] Add stubbed collector and provider integration tests.

Done when:

- [x] Serverless investigations with a time window collect metric evidence instead of returning a deferred warning.
- [x] Serverless metric evidence can classify `RUNNING_JOB_RESOURCE_DELAY` and `RUNNING_JOB_DATA_DELAY`.
- [x] Serverless metric failures do not break metadata/log investigation.
- [x] Existing EC2 behavior remains preserved.
- [x] Tests and lint pass.

## Slice 26: EMR On EKS Metadata and Logs

Status: Done

Goal: support EMR Containers job runs.

Tasks:

- [x] Add `emr_eks_collector.py`.
- [x] Use boto3 `emr-containers`:
  - [x] `describe_job_run`
  - [x] `list_job_runs` as needed
  - [x] `describe_virtual_cluster` when virtual-cluster context is needed
- [x] Extract:
  - [x] virtual cluster ID
  - [x] job run state
  - [x] retry policy/status
  - [x] release label
  - [x] execution role
  - [x] monitoring config
- [x] Discover EKS S3 logs:
  - [x] submitter logs
  - [x] driver pod logs
  - [x] executor pod logs
- [x] Discover EKS CloudWatch logs.

Done when:

- [x] Stubbed EKS job runs produce normalized context.
- [x] Synthetic EKS driver/executor logs classify through existing rules.

## Slice 27: EKS Pod/Kubernetes Diagnostics

Status: Done

Goal: make EKS useful beyond Spark stack traces.

Tasks:

- [x] Add optional Kubernetes diagnostics interface.
- [x] Keep diagnostics read-only:
  - [x] pod phase
  - [x] container status
  - [x] restart count
  - [x] OOMKilled
  - [x] ImagePullBackOff
  - [x] Evicted
  - [x] unschedulable/pending reason
- [x] Keep this optional, because Harrier may not have cluster API access.
- [x] Add findings:
  - [x] `EKS_DRIVER_POD_FAILED`
  - [x] `EKS_EXECUTOR_POD_EVICTED`
  - [x] `EKS_POD_PENDING`
  - [x] `EKS_IMAGE_PULL_FAILURE`

Done when:

- [x] EKS investigations still work without Kubernetes access.
- [x] With pod evidence, Harrier can distinguish Spark failure from pod scheduling/runtime failure.

## Slice 28: Runtime-Specific Recommendations

Status: Done

Goal: make recommendations fit each runtime.

Tasks:

- [x] Add recommendation types:
  - [x] `JOB_CONFIG`
  - [x] `OBSERVABILITY`
  - [x] `KUBERNETES`
- [x] Extend existing recommendations with runtime-specific patch hints:
  - [x] Serverless worker sizing
  - [x] Serverless monitoring config
  - [x] EKS pod template/resources
  - [x] EKS image/dependency fixes
  - [x] CloudWatch/S3 log enablement
- [x] Keep PR generation advisory and dry-run first.

Done when:

- [x] Existing EC2 recommendations remain unchanged.
- [x] Serverless/EKS findings produce relevant validation and rollback steps.

## Slice 29: Tool Contract and Docs Refresh

Status: Done

Goal: make this usable from AWS DevOps Agent.

Tasks:

- [x] Update MCP tool contracts docs.
- [x] Add prompt examples:
  - [x] EC2
  - [x] Serverless
  - [x] EKS
- [x] Update architecture docs.
- [x] Update security model for:
  - [x] `emr-serverless`
  - [x] `emr-containers`
  - [x] `logs`
  - [x] optional Kubernetes access

Done when:

- [x] Docs clearly show required IDs and permissions for each runtime.

## Slice 30: Demo Lab Serverless Scenarios

Status: Pending

Goal: live validation for the simpler new runtime.

Tasks:

- [ ] Add Terraform for EMR Serverless app.
- [ ] Add Spark job submission script.
- [ ] Add scenarios:
  - [ ] happy path
  - [ ] executor OOM
  - [ ] missing dependency
  - [ ] S3 path missing
  - [ ] bad input data
- [ ] Add expected findings.
- [ ] Extend validation harness with `runtime=emr_serverless`.

Done when:

- [ ] One live Serverless failure validates through Harrier.

## Slice 31: Demo Lab EKS Scenarios

Status: Pending

Goal: live validation for EMR on EKS.

Tasks:

- [ ] Add or document EKS prerequisite.
- [ ] Add EMR virtual cluster setup.
- [ ] Add job submission script.
- [ ] Add scenarios:
  - [ ] happy path
  - [ ] executor OOM
  - [ ] image/dependency failure
  - [ ] pod pending/resource pressure
  - [ ] S3 access denied
- [ ] Extend validation harness with `runtime=emr_eks`.

Done when:

- [ ] One live EKS failure validates through Harrier.
