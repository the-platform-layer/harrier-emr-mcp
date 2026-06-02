# Cloudflare Pages Docs Deployment

Harrier's documentation site is built with MkDocs Material and is intended to run at:

```text
https://docs.harrier.platformlayer.com
```

For the combined website and docs domain checklist, see [Harrier domain setup](domain-setup.md).

## Build Settings

Use these settings when creating the Cloudflare Pages project:

| Setting | Value |
| --- | --- |
| Project name | `harrier-docs` |
| Production branch | `main` |
| Build command | `python -m pip install -r docs/requirements.txt && python -m mkdocs build --strict` |
| Build output directory | `site` |
| Root directory | repository root |

The same build is available locally:

```bash
make docs-build
```

## GitHub Actions Deployment

The repository includes `.github/workflows/deploy-docs.yml`.

Required GitHub secrets:

```text
CLOUDFLARE_API_TOKEN
CLOUDFLARE_ACCOUNT_ID
```

Recommended Cloudflare API token permissions:

```text
Account / Cloudflare Pages / Edit
```

The workflow deploys the generated `site/` directory to the Cloudflare Pages project:

```text
harrier-docs
```

## Manual Cloudflare Setup

1. Open Cloudflare.
2. Go to **Workers & Pages**.
3. Create a **Pages** project.
4. Connect the GitHub repository:

   ```text
   the-platform-layer/harrier-emr-mcp
   ```

5. Use the build settings above.
6. Deploy once and confirm the default Pages URL works:

   ```text
   https://harrier-docs.pages.dev
   ```

## Custom Domain

In the `harrier-docs` Pages project:

1. Open **Custom domains**.
2. Add:

   ```text
   docs.harrier.platformlayer.com
   ```

3. If GoDaddy remains authoritative DNS, add this CNAME in GoDaddy:

   ```text
   Type:  CNAME
   Name:  docs.harrier
   Value: harrier-docs.pages.dev
   TTL:   1 hour
   ```

4. Wait for Cloudflare domain verification and SSL issuance.
5. Verify:

   ```bash
   dig docs.harrier.platformlayer.com CNAME +short
   curl -I https://docs.harrier.platformlayer.com
   ```

If the domain is moved to Cloudflare DNS later, Cloudflare Pages can manage the DNS record directly.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Cloudflare says domain is pending | Confirm the GoDaddy CNAME exactly targets `harrier-docs.pages.dev`. |
| Browser shows SSL error | Wait for certificate issuance, then retry with `https://`. |
| Site serves an old version | Check the `Deploy Docs` workflow run and the Cloudflare Pages deployment history. |
| MkDocs build fails | Run `make docs-build` locally and fix strict-mode warnings. |
