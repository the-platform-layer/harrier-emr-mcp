# Public Release Checklist

Use this checklist before making the repository public or cutting a tagged
release.

## Repository Surface

- Confirm repository description, website, and topics match
  [release-process.md](release-process.md).
- Confirm Issues are enabled.
- Confirm Discussions are enabled only if maintainers are ready to triage them.
- Confirm the GitHub social preview uses
  `docs/assets/social-preview.png`.
- Run the `Sync Labels` workflow after any label taxonomy change.
- Confirm `README.md`, `SECURITY.md`, `SUPPORT.md`, `CONTRIBUTING.md`,
  `CODE_OF_CONDUCT.md`, `MAINTAINERS.md`, `ROADMAP.md`, `CHANGELOG.md`, and
  `LICENSE` are present.

## Local Validation

```bash
make hygiene
make test
make lint
make local-sample
make docs-build
```

For deployment or infrastructure changes:

```bash
terraform -chdir=infra/terraform fmt -check -recursive
terraform -chdir=infra/terraform init -backend=false
terraform -chdir=infra/terraform validate
```

## Public Documentation

- Confirm [docs.harrier.theplatformlayer.com](https://docs.harrier.theplatformlayer.com)
  is live.
- Confirm [harrier.theplatformlayer.com](https://harrier.theplatformlayer.com)
  is live.
- Confirm README links point to public docs or repository files.
- Confirm maintainer-only docs stay out of MkDocs navigation unless they are
  intended for external users.
- Confirm the diagnosis showcase images render correctly.

## Security And Privacy

- Confirm `make hygiene` passes with no tracked local state, build output,
  caches, Terraform state, generated investigations, or credentials.
- Confirm `.env`, Terraform state, `.harrier-local/`, `site/`,
  `website/dist/`, and `website/node_modules/` remain ignored.
- Confirm security reporting points to private vulnerability reporting.
- Confirm CodeQL is expected to skip while private and run automatically once
  public.
- Confirm new AWS, Kubernetes, or GitHub permissions are documented in
  `docs/aws-permissions.md` and `docs/security-model.md`.

## Release

- Update `CHANGELOG.md`.
- Update `docs/compatibility.md` if runtime support or MCP contracts changed.
- Confirm CI is green on `main`.
- Follow [release-process.md](release-process.md) to create the semver tag.
- Confirm the GitHub release appears in the repository right pane.
- Confirm release notes link to the website, docs, MCP contracts, and DevOps
  Agent integration docs.
