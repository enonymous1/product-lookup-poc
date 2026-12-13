# product-lookup web frontend

Static site for product-lookup-poc: the GS1 story, the schema v2
reference, and a live GS1 Digital Link parser demo. Vite + vanilla
TypeScript, no framework, no server, no tracking.

## What it is

- **The story** — a timeline from the 1973 UPC recommendation to
  Sunrise 2027, drawn from the project's research dossier. Figures
  in that dossier (settlement amounts, fee tiers, API prices) are
  not repeated here as standalone facts; verify them against the
  dossier's cited sources before quoting them.
- **The schema** — the full v2 field reference, split into identity /
  metadata / provenance layers, with a sample record as the CLI
  returns it.
- **The demo** — paste a barcode or a Digital Link URI and see the
  GTIN-14, check-digit validation, and parsed Application
  Identifiers, all in the browser. Nothing is sent anywhere.
  The TypeScript in `src/gs1.ts` mirrors `src/product_lookup/gs1.py`
  and is tested against the same cases (`src/gs1.test.ts` vs
  `tests/test_gs1.py`).

## What it is not

Not a lookup service. There is no backend, no database, and no
public registry here — that is deliberate (see the site's "What this
is not" section). The lookup runs in the Python CLI, locally.

## Run it

```sh
cd web
npm ci
npm test       # Vitest
npm run dev    # local preview
npm run build  # -> dist/, Pages-ready (base: './')
```

GitHub Pages deploys from `.github/workflows/web.yml` on push to
`main` (validate → build → deploy); the Python CI in
`.github/workflows/ci.yml` also runs `npm test` + `npm run build`
for the frontend. Theme: Light/Dark/Auto picker in the nav
(picker-only, no palettes); the stored value is the mode, shared
with the frozen app via the `product-lookup-theme-mode` key.
