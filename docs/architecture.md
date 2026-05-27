# Architecture

Harrier is a headless MCP service consumed by AWS DevOps Agent.

Drop 1 deploys Harrier on ECS Fargate and exposes Streamable HTTP MCP tools. The service stores investigation state and evidence summaries separately from raw logs.

Demo scenarios are deliberately outside this repository.

## Spark Deploy Modes

Harrier must handle both Spark deploy modes:

- `cluster`: the driver runs in the YARN application, so driver logs are typically in YARN/container logs.
- `client`: the driver runs on the submitting host, such as the EMR primary node or Livy host, so driver logs may be in step/controller/Livy/primary-node logs.

Investigation input accepts `deploy_mode` as `client`, `cluster`, or `unknown`. When unknown, Harrier should infer it from EMR step arguments, Spark submit configuration, and log layout evidence.

## Long-Running Job Diagnosis

Harrier must investigate jobs that are still running and have not failed yet. In that path it should identify what the Spark job is doing now, explain likely delay drivers, and separate data issues from resource issues.

Data-delay signals include skewed stages, a small number of long-running tasks, excessive shuffle spill, unusually large input partitions, slow JDBC reads, and DB-side waits or bad plans.

Resource-delay signals include pending YARN containers, saturated cluster memory or vCPU, executor loss/retry churn, insufficient capacity, and HDFS or node health pressure.

When evidence is incomplete, Harrier should return a confidence-scored explanation and the missing evidence needed to confirm it rather than waiting for the job to fail.

## EMR Metadata Collection

The EMR collector reads same-account EMR metadata through boto3:

- `DescribeCluster` for cluster name, status, release label, applications, log URI, and instance collection type
- `ListInstanceGroups` for requested/running instance counts and group shape
- `DescribeStep` for step state, action on failure, timeline, failure details, and Spark submit arguments
- `ListSteps` for recent step context when the caller does not provide a step id

The collector normalizes recoverable AWS errors into warnings. Permission failures, missing cluster/step records, and missing step IDs should not crash the rest of an investigation.

Spark deploy mode is inferred from `spark-submit --deploy-mode` and `spark.submit.deployMode` where possible. Active YARN application IDs are extracted only when visible in EMR step metadata; otherwise S3/YARN log collection is responsible for correlation.

## S3 Log Collection

The S3 log collector samples archived EMR logs without loading whole objects:

- Parses EMR `s3://bucket/prefix` log URIs.
- Lists objects under the cluster log prefix with pagination.
- Identifies step logs, controller logs, and YARN/container logs.
- Uses Spark deploy mode to choose driver log layout:
  - client mode: step/controller logs are searched first for driver evidence.
  - cluster mode: YARN/container logs are searched first for driver evidence.
- Infers deploy mode from log layout only when the input and EMR step metadata are inconclusive, and warns when layout is ambiguous.
- Reads bounded byte ranges from each selected log object.
- Supports gzip-compressed log excerpts.
- Searches for classifier-relevant signals such as OOM, AccessDenied, dependency errors, shuffle spill, executor loss, HDFS pressure, and DB/JDBC errors.
- Redacts likely secrets before storing excerpts as evidence.
- Flags suspicious prompt-like text found inside logs so downstream reasoning can treat it as untrusted evidence.

## CloudWatch Metric Collection

The CloudWatch metrics collector reads EMR cluster metrics from `AWS/ElasticMapReduce`:

- Queries the caller's time window with a fixed 300-second period to match standard EMR metric resolution.
- Uses `JobFlowId` as the cluster dimension.
- Summarizes each metric into bounded datapoints, latest/min/max/average values, and a coarse trend.
- Treats missing metrics and CloudWatch permission failures as recoverable warnings.
- Derives resource-pressure flags from pending YARN apps/containers, low YARN available memory, HDFS utilization, and unhealthy/lost node metrics.
- Derives `running_job_data_delay_possible` when the cluster is active but CloudWatch does not show obvious resource pressure.
- Correlates supplied log timestamps that fall inside the metric window so later end-to-end investigation can align metrics with log evidence.
