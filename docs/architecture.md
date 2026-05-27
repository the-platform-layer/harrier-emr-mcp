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
