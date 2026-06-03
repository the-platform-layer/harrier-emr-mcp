# Harrier Product Website

Static product website for:

```text
https://harrier.theplatformlayer.com
```

The site is built with Astro and is intended for Cloudflare Pages.

## Local Development

```bash
npm install
npm run dev
```

From the repository root:

```bash
make website-build
make website-dev
```

## Cloudflare Pages Build Settings

| Setting | Value |
| --- | --- |
| Project name | `harrier-site` |
| Production branch | `main` |
| Root directory | `website` |
| Build command | `npm run build` |
| Build output directory | `dist` |

The custom domain target for the first production deployment is:

```text
harrier.theplatformlayer.com
```

Detailed deployment and DNS steps are in [cloudflare-pages.md](cloudflare-pages.md).
