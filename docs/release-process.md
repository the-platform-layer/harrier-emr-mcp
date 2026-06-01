# Release Process

Harrier uses semantic versioning for public releases.

## Version Format

```text
vMAJOR.MINOR.PATCH
```

Examples:

```text
v0.1.0
v0.2.0
v1.0.0
```

## Versioning Rules

| Change | Version |
| --- | --- |
| Backward-compatible docs, examples, recommendations, or classifier additions | Patch |
| New optional MCP response fields, new runtime evidence, new recommendation type with compatibility preserved | Minor |
| Removed fields, renamed categories, required request changes, incompatible storage or deployment changes | Major |

## Release Workflow

1. Update `CHANGELOG.md`.
2. Update [compatibility.md](compatibility.md) when runtime or contract support changes.
3. Confirm CI is green.
4. Create and push a semver tag:

   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```

5. GitHub Actions publishes:
   - a GitHub release
   - an ECR image tagged with the version
   - an ECR image tagged with the short commit SHA
   - `latest`

## Demo Deploys

Demo deploys are manual through `Deploy Demo`. They are not triggered by normal
pull requests.

