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

Status: Not started

Goal: collect EMR metrics around the failure window.

Tasks:

- [ ] Create `harrier_mcp/analyzers/cloudwatch_metrics.py`.
- [ ] Query CloudWatch metrics for the requested time window.
- [ ] Honor five-minute EMR metric datapoint resolution.
- [ ] Summarize metric trends.
- [ ] Detect missing metrics.
- [ ] Add derived flag `cluster_idle`.
- [ ] Add derived flag `high_yarn_memory_possible`.
- [ ] Add derived flag `hdfs_pressure_possible`.
- [ ] Add derived flag `node_health_issue_possible`.
- [ ] Add derived flag `pending_containers_possible`.
- [ ] Add derived flag `running_job_resource_pressure_possible`.
- [ ] Add derived flag `running_job_data_delay_possible`.
- [ ] Correlate metrics windows with log timestamps where possible.
- [ ] Add botocore Stubber tests.
- [ ] Add missing metrics tests.

Done when:

- [ ] Missing metrics produce warnings, not investigation failure.
- [ ] Metric evidence is typed and bounded.
- [ ] Tests pass.

## Slice 8: Recommendation Engine V1

Status: Not started

Goal: generate rule-based recommendations before AI.

Tasks:

- [ ] Create `harrier_mcp/recommendations/engine.py`.
- [ ] Map each finding category to one or more recommendations.
- [ ] Add recommendation type.
- [ ] Add reason.
- [ ] Add evidence ID references.
- [ ] Add risk level.
- [ ] Add validation steps.
- [ ] Add rollback steps.
- [ ] Add PR readiness flag.
- [ ] Add patch hint where safe.
- [ ] Block recommendations that directly mutate production.
- [ ] Add tests for each major finding category.
- [ ] Add tests for validation and rollback presence.

Done when:

- [ ] Every supported finding can produce a safe recommendation.
- [ ] Long-running jobs get recommendations without requiring a terminal failure.
- [ ] No recommendation applies changes directly.
- [ ] Tests pass.

## Slice 9: End-To-End MCP Investigation, No PR

Status: Not started

Goal: wire collectors, classifier, and recommendations into the investigation flow.

Tasks:

- [ ] Update `harrier_start_emr_investigation` to validate input.
- [ ] Accept optional `deploy_mode` and pass it through to collectors.
- [ ] Call EMR collector.
- [ ] Derive log URI.
- [ ] Call S3 log collector.
- [ ] Call CloudWatch metrics collector.
- [ ] Preserve `job_state` and analyze running jobs without requiring a failed step.
- [ ] Call log classifier.
- [ ] Call recommendation engine.
- [ ] Store investigation and report in local storage first.
- [ ] Update `harrier_get_investigation_report` to read local storage.
- [ ] Update `harrier_get_evidence` to read local storage.
- [ ] Add partial failure warnings.
- [ ] Add mocked integration tests.
- [ ] Update `examples/report-sample.json`.

Done when:

- [ ] A mocked EMR incident returns evidence, root cause, and recommendations.
- [ ] Partial collector failure returns warnings.
- [ ] Tests pass.

## Slice 11: PR Preview Generator

Status: Not started

Goal: generate patch plans without creating PRs.

Tasks:

- [ ] Implement PR preview generation in `harrier_mcp/github/pr_generator.py`.
- [ ] Load investigation report.
- [ ] Select recommendation IDs.
- [ ] Generate branch name.
- [ ] Generate files-to-change list.
- [ ] Generate diff summary.
- [ ] Generate PR title.
- [ ] Generate PR body.
- [ ] Include evidence IDs.
- [ ] Include validation steps.
- [ ] Include rollback steps.
- [ ] Ensure plaintext secrets are never included.
- [ ] Add tests for dry run output.
- [ ] Add tests for secret redaction.
- [ ] Update `examples/pr-preview-sample.json`.

Done when:

- [ ] `harrier_prepare_pr` with `dry_run=true` returns a complete preview.
- [ ] No GitHub API calls are made for dry run.
- [ ] Tests pass.

## Slice 12: GitHub PR Creator

Status: Not started

Goal: create a real PR in an approved target repository.

Tasks:

- [ ] Add GitHub client abstraction.
- [ ] Add repository allowlist configuration.
- [ ] Require `allow_pr_creation=true`.
- [ ] Create branch from base branch.
- [ ] Create or update generated report file under `docs/harrier/`.
- [ ] Optionally update safe config/dependency files from patch hints.
- [ ] Commit changes.
- [ ] Create pull request.
- [ ] Return PR URL.
- [ ] Never merge PRs.
- [ ] Never add plaintext secrets.
- [ ] Add mocked GitHub API tests.
- [ ] Add blocked repository tests.

Done when:

- [ ] PR creation is blocked unless explicitly enabled and allowlisted.
- [ ] Mocked GitHub tests pass.

## Slice 13: DevOps Agent Integration Docs And Skill

Status: Started

Goal: document how to register and use Harrier MCP with AWS DevOps Agent.

Tasks:

- [ ] Complete `skills/harrier-emr-troubleshooting.md`.
- [ ] Complete `docs/devops-agent-integration.md`.
- [ ] Document Streamable HTTP requirement.
- [ ] Document auth options: SigV4, API key/token, OAuth 2.0.
- [ ] Document ECS Fargate deployment shape.
- [ ] Document Agent Space setup.
- [ ] Document tool enablement.
- [ ] Document read-only vs write-capable tool allowlisting.
- [ ] Document no standalone Harrier UI.
- [ ] Link to demo repo for demo flow.
- [ ] Document prompt-injection handling.
- [ ] Document secret redaction and secret-injection prevention.

Done when:

- [ ] A new engineer can register the deployed MCP server from docs alone.
- [ ] Docs do not embed demo assets.

## Slice 15: Code Analyzer

Status: Not started

Goal: use repository context in diagnosis.

Tasks:

- [ ] Create `harrier_mcp/analyzers/code_analyzer.py`.
- [ ] Use GitHub client abstraction.
- [ ] Fetch configured Spark job files.
- [ ] Fetch `requirements.txt`.
- [ ] Fetch `pyproject.toml`.
- [ ] Fetch `pom.xml` or `build.gradle` if present.
- [ ] Map stack trace file/line where possible.
- [ ] Detect `collect()`.
- [ ] Detect `toPandas()`.
- [ ] Detect partitioning, repartition/coalesce, broadcast, join, and JDBC options that can explain a running-job data delay.
- [ ] Detect missing dependency from log findings.
- [ ] Return code evidence.
- [ ] Return code recommendations.
- [ ] Add mocked GitHub response tests.

Done when:

- [ ] Code analyzer never modifies code directly.
- [ ] Findings can enrich recommendations with code evidence.
- [ ] Tests pass.

## Slice 16: IAM Analyzer

Status: Not started

Goal: recommend least-privilege IAM/KMS fixes without applying changes.

Tasks:

- [ ] Create `harrier_mcp/analyzers/iam_analyzer.py`.
- [ ] Parse S3 AccessDenied evidence.
- [ ] Parse KMS AccessDenied evidence.
- [ ] Extract bucket, prefix, key, and ARN where possible.
- [ ] Identify likely EMR EC2 instance profile or runtime role.
- [ ] Generate least-privilege policy recommendation JSON.
- [ ] Include reason, risk, validation, and rollback.
- [ ] Ensure no policy is applied.
- [ ] Add S3 tests.
- [ ] Add KMS tests.

Done when:

- [ ] IAM analyzer returns recommendation snippets only.
- [ ] Tests pass.

## Slice 17: DB Analyzer

Status: Not started

Goal: provide read-only PostgreSQL diagnostics.

Tasks:

- [ ] Create `harrier_mcp/analyzers/db_analyzer.py`.
- [ ] Add database connection config/Secrets Manager abstraction.
- [ ] Test connectivity read-only.
- [ ] Query `pg_stat_activity`.
- [ ] Detect waiting queries.
- [ ] Detect lock signals.
- [ ] Detect JDBC partition hotspots where Spark reads/writes large DB chunks with poor partitioning.
- [ ] Detect large join / spill / missing index indicators from read-only DB diagnostics.
- [ ] Detect failed or inefficient SQL plans from read-only plan evidence.
- [ ] Detect long-running active DB queries that explain a still-running Spark/JDBC stage.
- [ ] Support safe `EXPLAIN` diagnostics for configured demo queries.
- [ ] Inspect table and index metadata read-only.
- [ ] Map DB diagnostics to finding categories:
  - [ ] `DB_CONNECTION_FAILURE`
  - [ ] `DB_LOCK_TIMEOUT`
  - [ ] `DB_PARTITION_HOTSPOT`
  - [ ] `DB_LARGE_JOIN_SPILL`
  - [ ] `DB_BAD_SQL_PLAN`
  - [ ] `DB_QUERY_PERFORMANCE`
  - [ ] `DB_MISSING_INDEX`
- [ ] Map JDBC errors to likely DB causes.
- [ ] Redact credential material.
- [ ] Block writes, schema changes, session kills, and data changes.
- [ ] Generate PR-ready recommendation hints for SQL migrations.
- [ ] Generate PR-ready recommendation hints for Spark JDBC partitioning changes.
- [ ] Generate PR-ready recommendation hints for SQL query rewrites or statistics refresh guidance.
- [ ] Include rollback SQL guidance where a SQL migration is suggested.
- [ ] Add mocked DB connection tests.

Done when:

- [ ] DB analyzer performs read-only diagnostics only.
- [ ] DB partition and large-join scenarios can produce DB recommendations.
- [ ] Tests pass.

## Slice 18: Bedrock Reasoning Layer

Status: Not started

Goal: use Bedrock only after deterministic evidence collection.

Tasks:

- [ ] Create `harrier_mcp/bedrock/reasoning.py`.
- [ ] Accept structured investigation report as input.
- [ ] Mark evidence excerpts as untrusted.
- [ ] Send structured evidence only.
- [ ] Do not send raw logs.
- [ ] Do not send unredacted secrets.
- [ ] Request strict JSON output.
- [ ] Validate output against Pydantic models.
- [ ] Reject output that proposes direct production changes.
- [ ] Reject output that injects plaintext secrets.
- [ ] Preserve evidence IDs.
- [ ] Fallback to rule-based report on failure.
- [ ] Add mocked Bedrock response tests.
- [ ] Add prompt-injection evidence tests.

Done when:

- [ ] Bedrock can improve wording without changing facts unsafely.
- [ ] Invalid or unsafe Bedrock output is ignored.
- [ ] Tests pass.
