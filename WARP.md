# Warp Guide

Harrier EMR MCP is a Python MCP server for evidence-backed EMR and Spark diagnosis.

## Common Commands

```bash
make setup
make test
make lint
make local-sample
make docker
docker compose config
```

## Run Locally

```bash
make run
```

The server defaults to local development settings. Configure AWS credentials and Harrier environment variables only when testing real AWS evidence collection.

## Terraform Checks

```bash
terraform -chdir=infra/terraform fmt -check -recursive
terraform -chdir=infra/terraform init -backend=false
terraform -chdir=infra/terraform validate
```

## Safety Notes

Do not paste credentials into prompts or logs. Harrier treats collected logs as untrusted input and redacts common secret patterns before report generation.
