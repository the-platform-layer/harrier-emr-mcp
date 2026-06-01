# Contributing To Harrier EMR MCP

Thanks for helping improve Harrier. This repo contains the production MCP
server, runtime collectors, recommendation engine, deployment infrastructure,
and AWS DevOps Agent integration docs.

## Development Setup

```bash
cd mcp-server
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python3 -m pytest
python3 -m ruff check .
```

## Good First Contributions

- add or improve a deterministic classifier rule
- add a regression fixture for a real EMR failure pattern
- improve runtime-specific documentation
- add examples for DevOps Agent prompts
- clarify a recommendation or rollback step

## Pull Request Checklist

- Keep changes scoped to one behavior or docs area.
- Add tests for classifier, report, recommendation, or contract changes.
- Update docs when changing MCP inputs, outputs, permissions, or findings.
- Do not commit generated local state, Terraform state, or credentials.
- Explain any AWS permissions introduced by the change.

## Adding A Finding Pattern

1. Add or update a scanner/classifier rule.
2. Add a focused regression test.
3. Map the finding to diagnosis checks and recommendations when needed.
4. Add a sample fixture or demo-lab scenario when the behavior is user-facing.
5. Update the MCP contract docs if the response shape changes.

## Repository Boundaries

Use this repo for production MCP code and docs. Use `harrier-emr-demo-lab` for
AWS demo infrastructure, Spark jobs, and live scenario validation.

