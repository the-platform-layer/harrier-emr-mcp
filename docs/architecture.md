# Architecture

Harrier is a headless MCP service consumed by AWS DevOps Agent.

Drop 1 deploys Harrier on ECS Fargate and exposes Streamable HTTP MCP tools. The service stores investigation state and evidence summaries separately from raw logs.

Demo scenarios are deliberately outside this repository.

## Spark Deploy Modes

Harrier must handle both Spark deploy modes:

- `cluster`: the driver runs in the YARN application, so driver logs are typically in YARN/container logs.
- `client`: the driver runs on the submitting host, such as the EMR primary node or Livy host, so driver logs may be in step/controller/Livy/primary-node logs.

Investigation input accepts `deploy_mode` as `client`, `cluster`, or `unknown`. When unknown, Harrier should infer it from EMR step arguments, Spark submit configuration, and log layout evidence.
