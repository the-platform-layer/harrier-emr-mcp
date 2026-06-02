# Social Preview Assets

Harrier keeps deterministic social assets in the repository so GitHub, the website, and the docs site can share a consistent visual language.

## Assets

| Asset | Path | Use |
| --- | --- | --- |
| MCP GitHub social preview | `docs/assets/social-preview.png` | Upload in GitHub repository settings |
| Website Open Graph image | `website/public/og-image.png` | `harrier.platformlayer.com` social sharing |
| Docs Open Graph image | `docs/assets/og-image.png` | `docs.harrier.platformlayer.com` social sharing |
| Editable MCP social preview | `docs/assets/social-preview.svg` | Source for social preview updates |
| Editable website Open Graph image | `website/public/og-image.svg` | Source for website OG updates |
| Editable docs Open Graph image | `docs/assets/og-image.svg` | Source for docs OG updates |

The demo lab repository has its own GitHub social preview asset:

```text
harrier-emr-demo-lab/docs/assets/social-preview.png
```

## GitHub Upload Steps

For each repository:

1. Open the GitHub repository.
2. Go to **Settings**.
3. Open **General**.
4. Scroll to **Social preview**.
5. Upload the relevant PNG:

   ```text
   docs/assets/social-preview.png
   ```

6. Save changes.

GitHub social previews should be `1280x640` PNG images under 1 MB when possible.

## Regenerate PNG Files

The PNG files are rendered from SVG sources with ImageMagick:

```bash
magick docs/assets/social-preview.svg docs/assets/social-preview.png
magick docs/assets/og-image.svg docs/assets/og-image.png
magick website/public/og-image.svg website/public/og-image.png
```

For the demo lab:

```bash
magick docs/assets/social-preview.svg docs/assets/social-preview.png
```
