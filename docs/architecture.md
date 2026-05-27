# Architecture

Harrier is a headless MCP service consumed by AWS DevOps Agent.

Drop 1 deploys Harrier on ECS Fargate and exposes Streamable HTTP MCP tools. The service stores investigation state and evidence summaries separately from raw logs.

Demo scenarios are deliberately outside this repository.

