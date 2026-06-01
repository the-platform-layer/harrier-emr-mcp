# Roadmap

This roadmap is intentionally high level. It describes the direction for Harrier EMR MCP without promising specific delivery dates.

## Current Focus

- Keep EMR on EC2, EMR Serverless, and EMR on EKS investigations consistent through one runtime-aware evidence model.
- Improve the human diagnosis report so AWS DevOps Agent shows clear initial checks, evidence cards, log excerpts, and next exploration steps.
- Expand finding coverage where logs are common and remediation can be explained safely.
- Keep AWS, Kubernetes, and GitHub permissions narrow and documented.

## Near-Term Work

| Area | Direction |
| --- | --- |
| Diagnosis quality | More golden reports, better inconclusive-check wording, and stronger evidence confidence scoring |
| Serverless parity | Broader worker sizing, monitoring config, and CloudWatch/S3 log coverage |
| EMR on EKS parity | Better pod evidence mapping while keeping Kubernetes API access optional |
| Recommendations | Runtime-specific validation and rollback steps for safe dry-run PR previews |
| DevOps Agent UX | More prompt examples and report formatting tuned for human triage |
| Operations | Stronger release notes, compatibility tracking, and deployment examples |

## Later Work

- Pluggable diagnosis rule packs for organization-specific Spark and data-platform patterns.
- Richer metric correlation across EMR, Spark, CloudWatch, and Kubernetes evidence.
- Optional archived known-issue matching backed by sanitized local knowledge bases.
- Additional MCP client examples beyond AWS DevOps Agent.

## Out Of Scope For Now

- A standalone chat UI.
- Automatic production fixes without human review.
- Mandatory Kubernetes API access for EMR on EKS investigations.
- Storing raw unredacted logs in the repository.
