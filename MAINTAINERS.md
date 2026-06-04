# Maintainers

This project is maintained by the Harrier EMR MCP maintainers.

## Maintainer Responsibilities

- Keep the MCP tool contracts stable and documented.
- Review changes that affect AWS permissions, Kubernetes access, GitHub write access, or report output.
- Require tests for new findings, runtime collectors, and recommendation behavior.
- Keep demo-only behavior out of this repository.
- Protect user trust by treating logs and prompts as untrusted input.

## Review Areas

| Area | Review Expectations |
| --- | --- |
| Runtime collectors | Check API permissions, pagination, time bounds, and missing-evidence behavior |
| Diagnosis report | Check readability, table formatting, evidence separation, and inconclusive wording |
| Recommendations | Check validation steps, rollback steps, and dry-run safety |
| Security | Check redaction, prompt injection handling, IAM/Kubernetes scope, and GitHub write controls |
| Infrastructure | Check Terraform validation, least privilege, and operational rollback paths |

## Decision Process

Small fixes can be merged after normal review and passing CI. Changes that alter architecture, security posture, storage behavior, or MCP contracts should add an Architecture Decision Record under `docs/adr/`.

## Release Stewardship

Releases should follow `maintainer/release-process.md`, update `CHANGELOG.md`, and include compatibility notes when runtime support or tool contracts change.

## Maintainer Documentation

These pages are intentionally kept out of the external docs site navigation, but
remain tracked in the repository for maintainers:

- [Harrier domain setup](maintainer/domain-setup.md)
- [Cloudflare Pages docs deployment](maintainer/cloudflare-pages.md)
- [Cloudflare Pages website deployment](website/cloudflare-pages.md)
- [Social preview assets](maintainer/social-assets.md)
- [Known issue archive](maintainer/known-issue-archive.md)
- [Release process](maintainer/release-process.md)
- [Public release checklist](maintainer/public-release-checklist.md)
- [GitHub labels](maintainer/labels.md)
