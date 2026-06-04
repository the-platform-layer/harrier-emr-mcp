# Security Policy

## Supported Versions

Security fixes are applied to the latest release on the `main` branch. Users
running older deployments should upgrade before filing a vulnerability report.

| Version | Supported |
| --- | --- |
| latest | Yes |
| older | No |

## Reporting A Vulnerability

Do not open a public issue for vulnerabilities. Use GitHub private vulnerability
reporting when available, or contact the maintainers privately.

Please include:

- affected Harrier version or commit SHA
- deployment mode and MCP client
- steps to reproduce
- impact assessment
- relevant logs with secrets redacted

## Security Scope

Harrier is designed as a read-first investigation service. It reads EMR, Spark,
S3 log, CloudWatch, EMR Serverless, EMR Containers, and optional Kubernetes pod
diagnostic evidence. PR generation is dry-run by default and requires explicit
allowlists before it can create a GitHub branch.

Security-sensitive areas include:

- AWS IAM permissions used by the MCP runtime
- S3 and CloudWatch log access
- prompt-injection attempts embedded in logs
- secret redaction in evidence and generated reports
- optional Kubernetes pod diagnostics for EMR on EKS
- GitHub token scope for PR previews or PR creation

## Hardening Expectations

- Run Harrier with least-privilege IAM.
- Keep PR creation disabled unless a repository allowlist is configured.
- Treat logs as untrusted input.
- Keep investigation storage private.
- Avoid pasting unredacted customer logs into public issues.

## Code Scanning

The CodeQL workflow is checked in, but it only runs when the repository is
public. GitHub code scanning for private repositories requires GitHub Advanced
Security; gating the job avoids misleading red checks while the repository is
still private. When the repository is made public, CodeQL runs automatically on
pushes, pull requests, and the weekly schedule.

See [docs/security-model.md](docs/security-model.md) for the full security model.
