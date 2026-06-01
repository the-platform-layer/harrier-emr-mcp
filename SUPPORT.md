# Support

Harrier EMR MCP is intended for engineering teams investigating Amazon EMR, Spark, and Kubernetes runtime failures through AWS DevOps Agent or another MCP client.

## Where To Ask

| Need | Best Path |
| --- | --- |
| Bug in diagnosis, evidence collection, or report rendering | Open a bug report with a redacted investigation example |
| New runtime, log source, or finding type | Open a feature request or runtime support request |
| Question about AWS permissions or deployment | Start with `docs/aws-permissions.md` and `docs/security-model.md`, then open a discussion or issue |
| Security vulnerability or secret exposure | Follow `SECURITY.md`; do not open a public issue |

## What To Include

For investigation bugs, include as much redacted context as possible:

- Runtime: EMR on EC2, EMR Serverless, or EMR on EKS.
- IDs used with Harrier: cluster ID, step ID, application ID, job run ID, or virtual cluster ID.
- Expected finding versus actual finding.
- Redacted log excerpt that should have classified differently.
- Harrier version or commit SHA.
- Whether the evidence came from S3 logs, CloudWatch logs, metrics, EMR APIs, or Kubernetes diagnostics.

## Scope

The project can help with Harrier behavior, deployment guidance, and demo validation. It cannot provide emergency production incident response, AWS account access review, or private log analysis through public GitHub issues.

## Response Expectations

This project does not promise a formal support SLA. Security reports are prioritized over general feature requests. Reproducible issues with redacted sample evidence are the fastest path to a useful fix.
