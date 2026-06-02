# Cloudflare Pages Website Deployment

Harrier's product website is built with Astro and is intended to run at:

```text
https://harrier.platformlayer.com
```

For the combined website and docs domain checklist, see [Harrier domain setup](../docs/domain-setup.md).

## Build Settings

Use these settings when creating the Cloudflare Pages project:

| Setting | Value |
| --- | --- |
| Project name | `harrier-site` |
| Production branch | `main` |
| Root directory | `website` |
| Build command | `npm run build` |
| Build output directory | `dist` |

The same build is available from the repository root:

```bash
make website-build
```

## GitHub Actions Deployment

The repository includes `.github/workflows/deploy-website.yml`.

Required GitHub secrets:

```text
CLOUDFLARE_API_TOKEN
CLOUDFLARE_ACCOUNT_ID
```

Recommended Cloudflare API token permissions:

```text
Account / Cloudflare Pages / Edit
```

The workflow deploys the generated `website/dist/` directory to the Cloudflare Pages project:

```text
harrier-site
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
   https://harrier-site.pages.dev
   ```

## Custom Domain

In the `harrier-site` Pages project:

1. Open **Custom domains**.
2. Add:

   ```text
   harrier.platformlayer.com
   ```

3. If GoDaddy remains authoritative DNS, add this CNAME in GoDaddy:

   ```text
   Type:  CNAME
   Name:  harrier
   Value: harrier-site.pages.dev
   TTL:   1 hour
   ```

4. Wait for Cloudflare domain verification and SSL issuance.
5. Verify:

   ```bash
   dig harrier.platformlayer.com CNAME +short
   curl -I https://harrier.platformlayer.com
   ```

If the domain is moved to Cloudflare DNS later, Cloudflare Pages can manage the DNS record directly.

## Local Verification

Build the site:

```bash
make website-build
```

Serve the generated static output:

```bash
python3 -m http.server 4174 --directory website/dist
```

Then open:

```text
http://127.0.0.1:4174
```

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Cloudflare says domain is pending | Confirm the GoDaddy CNAME exactly targets `harrier-site.pages.dev`. |
| Browser shows SSL error | Wait for certificate issuance, then retry with `https://`. |
| Site serves an old version | Check the `Deploy Website` workflow run and the Cloudflare Pages deployment history. |
| Build fails | Run `make website-build` locally and inspect Astro output. |
