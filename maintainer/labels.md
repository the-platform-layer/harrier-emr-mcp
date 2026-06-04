# GitHub Labels

Harrier stores its public label taxonomy in
[`.github/labels.json`](../.github/labels.json). The
[`Sync Labels`](../.github/workflows/sync-labels.yml) workflow creates or
updates those labels in GitHub.

The workflow is intentionally non-destructive: it does not delete labels that
are not in the JSON file.

## Label Taxonomy

| Label | Purpose |
| --- | --- |
| `bug` | Incorrect behavior or regression |
| `enhancement` | New capability or improvement |
| `docs` | Documentation-only change |
| `security` | Security model, permissions, or vulnerability work |
| `runtime/ec2` | EMR on EC2 behavior |
| `runtime/serverless` | EMR Serverless behavior |
| `runtime/eks` | EMR on EKS behavior |
| `diagnosis` | Classifier, findings, report format, or recommendations |
| `mcp-contract` | Tool inputs, outputs, or compatibility |
| `needs-triage` | Needs maintainer review before prioritization |
| `dependencies` | Automated dependency update |
| `github-actions` | GitHub Actions dependency or workflow update |
| `python` | Python package or runtime dependency update |
| `docker` | Dockerfile or container dependency update |
| `terraform` | Terraform provider, module, or infrastructure dependency update |
| `good first issue` | Scoped contributor-friendly task |
| `help wanted` | Maintainer-approved external contribution |

## Sync Labels

Run the workflow manually after changing labels:

```bash
gh workflow run "Sync Labels" --repo the-platform-layer/harrier-emr-mcp
```

The workflow also runs on pushes that change `.github/labels.json`.
