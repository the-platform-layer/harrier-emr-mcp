# Contributing To Harrier EMR MCP

Thanks for helping improve Harrier. This repo contains the production MCP
server, runtime collectors, recommendation engine, deployment infrastructure,
and AWS DevOps Agent integration docs.

## Before You Start

- Read [AGENTS.md](AGENTS.md) for the project boundary, safe defaults, and
  source layout.
- Use [harrier-emr-demo-lab](https://docs.harrier.theplatformlayer.com/demo-lab/)
  for disposable AWS scenarios and Spark demo jobs.
- Open an issue before large changes to MCP contracts, AWS permissions,
  Kubernetes access, report structure, or recommendation behavior.
- Keep raw logs, account IDs, credentials, and customer data out of public
  issues, PRs, fixtures, and screenshots.

## Development Setup

```bash
make setup
make test
make lint
make hygiene
make local-sample
```

`make local-sample` runs a no-AWS investigation fixture and writes generated
output under `.harrier-local/`, which should not be committed.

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

## Validation Expectations

Use the narrowest validation that proves the change:

| Change type | Expected validation |
| --- | --- |
| Classifier or finding | focused pytest plus a fixture or sample evidence |
| Report formatting | pytest or golden report coverage for visible output |
| MCP contract | tests plus `docs/mcp-tool-contracts.md` update |
| AWS collector | tests for missing evidence, pagination, and bounded reads |
| Permissions | `docs/aws-permissions.md` and `docs/security-model.md` updates |
| Deployment | Terraform format/validate and rollback notes |
| Repository hygiene | `make hygiene` |

## Adding A Finding Pattern

1. Add or update a scanner/classifier rule.
2. Add a focused regression test.
3. Map the finding to diagnosis checks and recommendations when needed.
4. Add a sample fixture or demo-lab scenario when the behavior is user-facing.
5. Update the MCP contract docs if the response shape changes.

## Repository Boundaries

Use this repo for production MCP code and docs. Use `harrier-emr-demo-lab` for
AWS demo infrastructure, Spark jobs, and live scenario validation.

## Security And Privacy

Treat every log line as untrusted input. Redact secrets before adding fixtures,
reports, or screenshots. Keep PR creation behavior guarded and dry-run by
default unless explicit repository allowlists are configured.
