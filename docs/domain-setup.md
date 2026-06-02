# Harrier Domain Setup

This guide covers the manual setup for the two first Harrier public surfaces:

```text
harrier.platformlayer.com        Product website
docs.harrier.platformlayer.com   Documentation site
```

The recommended first pass keeps GoDaddy as the authoritative DNS provider and uses Cloudflare Pages for hosting. This is enough for Harrier subdomains and avoids a full `platformlayer.com` nameserver cutover while the sites are being brought online.

## Target Architecture

| Surface | Cloudflare Pages project | Default Pages URL | Custom domain |
| --- | --- | --- | --- |
| Product website | `harrier-site` | `harrier-site.pages.dev` | `harrier.platformlayer.com` |
| Docs site | `harrier-docs` | `harrier-docs.pages.dev` | `docs.harrier.platformlayer.com` |

## Before You Start

Confirm these are available:

- Access to the Cloudflare account that will host Pages projects.
- Access to GoDaddy DNS for `platformlayer.com`.
- GitHub repository access for `the-platform-layer/harrier-emr-mcp`.
- Optional GitHub secrets for automated deploys:

  ```text
  CLOUDFLARE_API_TOKEN
  CLOUDFLARE_ACCOUNT_ID
  ```

## Step 1: Create The Website Pages Project

In Cloudflare:

1. Open **Workers & Pages**.
2. Select **Create application**.
3. Select **Pages**.
4. Connect GitHub.
5. Choose:

   ```text
   the-platform-layer/harrier-emr-mcp
   ```

6. Configure the project:

   | Setting | Value |
   | --- | --- |
   | Project name | `harrier-site` |
   | Production branch | `main` |
   | Root directory | `website` |
   | Build command | `npm run build` |
   | Build output directory | `dist` |

7. Deploy once.
8. Confirm the default Pages URL works:

   ```text
   https://harrier-site.pages.dev
   ```

## Step 2: Create The Docs Pages Project

In Cloudflare:

1. Open **Workers & Pages**.
2. Select **Create application**.
3. Select **Pages**.
4. Connect the same GitHub repository:

   ```text
   the-platform-layer/harrier-emr-mcp
   ```

5. Configure the project:

   | Setting | Value |
   | --- | --- |
   | Project name | `harrier-docs` |
   | Production branch | `main` |
   | Root directory | repository root |
   | Build command | `python -m pip install -r docs/requirements.txt && python -m mkdocs build --strict` |
   | Build output directory | `site` |

6. Deploy once.
7. Confirm the default Pages URL works:

   ```text
   https://harrier-docs.pages.dev
   ```

## Step 3: Add Cloudflare Pages Custom Domains

In the `harrier-site` Pages project:

1. Open **Custom domains**.
2. Add:

   ```text
   harrier.platformlayer.com
   ```

In the `harrier-docs` Pages project:

1. Open **Custom domains**.
2. Add:

   ```text
   docs.harrier.platformlayer.com
   ```

Cloudflare will wait for DNS records before the custom domains become active.

## Step 4: Add GoDaddy DNS Records

In GoDaddy:

1. Open **Domain Portfolio**.
2. Select:

   ```text
   platformlayer.com
   ```

3. Open **DNS**.
4. Add or update these records:

   | Type | Name | Value | TTL |
   | --- | --- | --- | --- |
   | `CNAME` | `harrier` | `harrier-site.pages.dev` | 1 hour |
   | `CNAME` | `docs.harrier` | `harrier-docs.pages.dev` | 1 hour |

Do not include `https://` in the CNAME value.

## Step 5: Verify DNS

Run:

```bash
dig harrier.platformlayer.com CNAME +short
dig docs.harrier.platformlayer.com CNAME +short
```

Expected output:

```text
harrier-site.pages.dev.
harrier-docs.pages.dev.
```

DNS changes can take a few minutes. If GoDaddy already had records for either name, propagation may take longer.

## Step 6: Verify HTTPS

After Cloudflare marks both custom domains as active, run:

```bash
curl -I https://harrier.platformlayer.com
curl -I https://docs.harrier.platformlayer.com
```

Expected:

```text
HTTP/2 200
```

or a successful `HTTP/3`/`HTTP/2` response depending on the client.

## Step 7: Enable GitHub Deploy Workflows

The repository has two deployment workflows:

| Workflow | Cloudflare Pages project | Domain |
| --- | --- | --- |
| `.github/workflows/deploy-website.yml` | `harrier-site` | `harrier.platformlayer.com` |
| `.github/workflows/deploy-docs.yml` | `harrier-docs` | `docs.harrier.platformlayer.com` |

Add these GitHub repository secrets:

```text
CLOUDFLARE_API_TOKEN
CLOUDFLARE_ACCOUNT_ID
```

Recommended token permission:

```text
Account / Cloudflare Pages / Edit
```

Then run the workflows manually once from GitHub Actions, or push a change under `website/` or `docs/`.

## Optional Automation

The repository includes dry-run-first scripts for repeatable domain setup.

Show the full plan without making changes:

```bash
make domain-plan
```

This runs:

```bash
scripts/domain/configure-cloudflare-pages-domain.sh
scripts/domain/configure-godaddy-cname.sh
```

Apply Cloudflare Pages custom domains:

```bash
export CLOUDFLARE_API_TOKEN="..."
export CLOUDFLARE_ACCOUNT_ID="..."
APPLY=1 scripts/domain/configure-cloudflare-pages-domain.sh
```

Apply GoDaddy CNAME records:

```bash
export GODADDY_API_KEY="..."
export GODADDY_API_SECRET="..."
APPLY=1 scripts/domain/configure-godaddy-cname.sh
```

Verify DNS and HTTPS:

```bash
make domain-verify
```

If DNS is still propagating and you only want to check CNAME records:

```bash
VERIFY_HTTPS=0 scripts/domain/verify-harrier-domains.sh
```

Script defaults:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DOMAIN` | `platformlayer.com` | Root domain used to derive Harrier hostnames |
| `APPLY` | `0` | Dry-run mode unless set to `1` |
| `TTL` | `3600` | GoDaddy CNAME TTL |
| `VERIFY_HTTPS` | `1` | Also check HTTPS endpoints during verification |

The automation assumes the Cloudflare Pages projects already exist:

```text
harrier-site
harrier-docs
```

## GoDaddy DNS Versus Cloudflare DNS

Keeping GoDaddy DNS is acceptable for these Harrier subdomains. The tradeoff is that Cloudflare cannot automatically create the DNS records for you, so the CNAMEs must be maintained in GoDaddy.

Moving DNS to Cloudflare later is better if `platformlayer.com` becomes a larger content site with a root landing page, blog, videos, podcast pages, and more product subdomains. That later change does not require transferring the domain registration away from GoDaddy; it only changes authoritative nameservers.

## Troubleshooting

| Symptom | Likely Cause | Fix |
| --- | --- | --- |
| Cloudflare custom domain stays pending | GoDaddy CNAME is missing, misspelled, or points to the wrong Pages project | Recheck the CNAME `Name` and `Value` fields in GoDaddy |
| `dig` returns no result | DNS record has not propagated or was added under the wrong name | Confirm `harrier` and `docs.harrier` are the exact GoDaddy names |
| `dig` returns a different target | An old DNS record still exists | Delete or replace the old record |
| Browser shows an SSL error | Cloudflare certificate is still being issued | Wait and retry after Cloudflare marks the custom domain active |
| Cloudflare returns an unexpected site | The custom domain was attached to the wrong Pages project | Remove and re-add it to the correct Pages project |
| Website deploy succeeds but domain shows older content | Browser/CDN cache or old deployment | Check Cloudflare Pages deployment history and hard-refresh |
| GitHub workflow fails during deploy | Missing or under-scoped Cloudflare token | Check `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, and token permissions |

## Manual Checklist

- [ ] `harrier-site` Pages project created.
- [ ] `harrier-docs` Pages project created.
- [ ] `https://harrier-site.pages.dev` loads.
- [ ] `https://harrier-docs.pages.dev` loads.
- [ ] `harrier.platformlayer.com` added to `harrier-site`.
- [ ] `docs.harrier.platformlayer.com` added to `harrier-docs`.
- [ ] GoDaddy CNAME `harrier -> harrier-site.pages.dev` added.
- [ ] GoDaddy CNAME `docs.harrier -> harrier-docs.pages.dev` added.
- [ ] `dig` returns both expected CNAMEs.
- [ ] Both custom domains load over HTTPS.
- [ ] GitHub deployment secrets are configured.
- [ ] Deploy workflows have run successfully.
