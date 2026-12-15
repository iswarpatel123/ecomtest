# Ad creatives — terminal workflow (no Solid, no Playwright)

The PNG is the **creative image only**. Meta primary text, headline and CTA
button are set in Ads Manager, **outside** this image. There are deliberately
no CTA buttons, headlines or badges inside any template — each template even
QA-asserts their absence (`no-cta-in-creative`).

## Templates

| template      | what it is                                          | slots                                                       |
|---------------|------------------------------------------------------|-------------------------------------------------------------|
| `clean`       | full-bleed photo, subtle vignette, zero in-image text | `backgroundImage`                                          |
| `circle-inset`| photo + circular detail inset, zero in-image text    | `backgroundImage`, `circleImage`, `circleSide` (left/right) |
| `postit`      | full-bleed sticky note, handwritten bullet list only | `title`, `lines` (2–7 strings), `footer` |

Image refs: `thoughtful` (lifestyle photo), `knees` (clinical photo),
`postit` (sticky-note art, automatic), an `http(s)` URL, or a local path.

## Agent workflow

```bash
node ads/render.mjs <clean|circle-inset|postit|all> [--slots path.json] [--out out.png] [--skip-qa]
```

1. Agent picks a template and writes/fills a slots JSON (see `ads/slots/*.example.json`).
2. `render.mjs` validates slots, injects them into the standalone template HTML.
3. Plain Chrome headless screenshots exact **1080×1080** PNG → `ads/out/`.
4. QA runs automatically: real headless layout measurements (canvas size,
   image loaded, text fits after auto-shrink, elements inside canvas, circle
   geometry, safe margins, no-CTA guard) + PNG dimension check.
5. Exit code 0 = PASS, 1 = FAIL with named checks.

Examples:

```bash
node ads/render.mjs postit
node ads/render.mjs circle-inset --slots my-slots.json --out /tmp/creative.png
node ads/render.mjs all
```

## Meta mapping (outside the image)

| Meta field     | example                                              |
|----------------|------------------------------------------------------|
| Primary text   | One scoop a day. No pills, no chalky taste.          |
| Headline       | Move easier by next month                            |
| CTA button     | Shop Now (native Meta button, not baked into pixels) |
| Creative image | the PNG this workflow produces                       |

## Requirements

- Node (built-ins only, zero npm deps for this workflow).
- Chrome/Chromium. Override path with `CHROME_PATH` if not auto-found.
- Playwright is **not** needed. If you later want it (parallel batch Fleet
  rendering), each `ads/templates/*/template.html` already works as a
  Playwright `page.goto(file://…)` + `locator('#ad-canvas').screenshot()` target.
