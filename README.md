# product-lookup-poc

[![CI](https://github.com/enonymous1/product-lookup-poc/actions/workflows/ci.yml/badge.svg)](https://github.com/enonymous1/product-lookup-poc/actions/workflows/ci.yml)
[![Deploy web frontend to GitHub Pages](https://github.com/enonymous1/product-lookup-poc/actions/workflows/web.yml/badge.svg)](https://github.com/enonymous1/product-lookup-poc/actions/workflows/web.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> **Barcode in, schematized product record out.** An offline-first
> proof of concept for local use: name, brand, description, image —
> with the provenance of every answer recorded. Stdlib only, no
> server, no account, no key. (The repository is public; the tool
> itself is not a service and publishes no registry.)

![Architecture: sources → pipeline → schema → store, with the ingest manifest as a provenance side-channel](docs/assets/architecture.svg)

## Description

A barcode is a key, not a product. This project looks that key up in open
data first, returns one record in one schema, and proves where it came
from. It exists because the universal open product databases failed three
times (Product Open Data stalled, Datakick shut down in 2020, Brocade.io
was archived in 2025) — on server costs, data pollution, and no B2B
incentive. This one is deliberately small and local: it looks
things up, it does not publish a registry.

Every source produces the same `Product`:

```json
{
  "barcode": "049000050103",
  "barcode_normalized": "49000050103",
  "name": "Coca-Cola",
  "brand": "Coca-Cola",
  "description": "",
  "image_url": "https://…/cola.jpg",
  "image_local_path": "data/images/49000050103-abc123.jpg",
  "source": "openfoodfacts",
  "source_url": "https://world.openfoodfacts.org/product/049000050103",
  "gtin14": "00049000050103",
  "gtin_format": "UPC-A",
  "fetched_at": "2026-11-06T…",
  "confidence": 1.0,
  "degraded": false
}
```

Sources never invent a field and never pass a null through — nulls and
blanks are filtered at the schema boundary, and a record that violates
its invariants (bad confidence, non-http URL, no digits in the barcode)
raises instead of being written.

### Source priority (first hit wins)

1. **Ingested SQLite** (`data/products.db`) — dumps you already ingested.
   This is what makes deleting the big files safe.
2. **Local dumps** (`--dump`, repeatable, first file wins) — OpenFoodFacts /
   Open Products Facts CSV (`.gz` ok), OFF JSONL (`.jsonl.gz`), and USDA
   FoodData Central zips. Downloaded once by hand, parsed locally, no key,
   no rate limit.
3. **OpenFoodFacts API** — free, no key, food-only, no pricing. 1 req/s,
   pacing inside the client. A 429 marks the run `degraded`.
4. **Generic web** (`lookup <barcode> --url <page>`) — JSON-LD `Product`
   and Open Graph tags only. No per-site selectors, no login, no evasion.
   `robots.txt` is checked first; a disallow is a miss. Use only on pages
   whose terms allow personal automated access.
5. **Go-UPC bulk** — stub only. The API ($74.95/mo) is not wired up;
   the bulk path reads a hand-downloaded bulk-export CSV. No key stored.

### The schema, in three layers

- **Core** (`schema.py`): barcode, normalized barcode, name, brand,
  description, image URL / local path, source, source URL, confidence,
  degraded flag, fetched/updated timestamps.
- **GS1 identity layer, v2** (`gs1.py`): `gtin14` — the canonical key,
  any valid GTIN-8 / UPC-A / EAN-13 / GTIN-14 left-padded to 14 digits,
  check digit validated with the GS1 Mod-10 algorithm (an 11-digit UPC
  with its check digit stripped upstream is reconstructed first);
  `gtin_format`; `digital_link_uri` — **derived** from `gtin14` plus a
  resolver domain, never the primary key (a resolver can move; a GTIN
  cannot); `resolver_domain`, `batch_lot` (AI 10), `serial_number`
  (AI 21), `expiry_date` (AI 17, YYMMDD as printed). The same logic lives
  in TypeScript in `web/src/gs1.ts`, tested against the Python side.
  Try it: `product-lookup gs1 3017620422003 --domain id.brand.com`, or
  `product-lookup gs1 https://id.brand.com/01/03017620422003/10/LOT42?17=271231`.
- **Dynamic layer + JSON-LD, v2.1**: rigid core columns stay rigid;
  category-specific data lives in `properties` (Schema.org
  `additionalProperty`, names canonicalized through an alias table —
  "storage" → "Storage Capacity", "colour" → "Color" — units as
  UN/CEFACT Rec 20 codes where one exists, `unitText` only otherwise)
  and `links` (`gs1:hasLink`, prefixed `linkType` + http(s) URL),
  plus `category`, `sku` (seller-specific, never a key), `mpn`, and
  `updated_at`. Stored in SQLite as JSON text (`properties_json`,
  `links_json` — SQLite has no JSONB; `json_extract()` covers what
  this POC needs). `product-lookup lookup <barcode> --jsonld` prints
  the Schema.org Product + GS1 Web Vocabulary export; `to_dict()`
  stays the flat canonical record.

### The static frontend

`web/` is a Vite + TypeScript static site — the GS1 story (1973–2027),
the schema reference, and a live Digital Link parser demo. It is a
story and a reference, not a lookup service: the lookup stays in this
CLI, locally. See `web/README.md`.

Real captures — desktop and mobile, dark and light, for the story
site and the frozen app. `screenshots/manifest.json` records the
capture conditions and the commit they were taken at, so a stale
shot is detectable.

Story site, desktop:

| <img src="screenshots/desktop-dark.png" width="480" alt="Story site on desktop, dark mode: sticky nav with theme picker, hero, verified-numbers cards"> | <img src="screenshots/desktop-light.png" width="480" alt="The same page, light mode"> |
| --- | --- |

Story site, mobile:

| <img src="screenshots/mobile-dark.png" width="300" alt="Story site on a phone, dark mode"> | <img src="screenshots/mobile-light.png" width="300" alt="The same page on a phone, light mode"> |
| --- | --- |

Frozen app (seed data only), desktop:

| <img src="screenshots/app-desktop-dark.png" width="480" alt="Frozen lookup app on desktop, dark mode: sample-data banner and seed products"> | <img src="screenshots/app-desktop-light.png" width="480" alt="The same app, light mode"> |
| --- | --- |

Frozen app, mobile:

| <img src="screenshots/app-mobile-dark.png" width="300" alt="Frozen lookup app on a phone, dark mode"> | <img src="screenshots/app-mobile-light.png" width="300" alt="The same app on a phone, light mode"> |
| --- | --- |

### What this is not

- Not a retailer scraper. Live scraping is the last adapter, generic
  markup only, robots-respecting, and off by default.
- Not a pricing source. OFF/OPF/USDA carry no retail prices; pricing
  belongs in the inventory layer, as in the 208-scan dashboard.
- Not a public service. Local-use POC, local data only — the
  repository is public, the tool publishes no registry.

## Prerequisites

- **Python 3.10+** (3.10–3.13 in CI, on Ubuntu and Windows).
  Runtime is stdlib only — no third-party packages to install for the
  CLI itself.
- **pip** (or `pipx` / `venv` of your choice) for the editable install
  and dev tools.
- **Node 22+ and npm** — only for the `web/` frontend (`npm ci`,
  `npm test`, `npm run build`).
- **Disk space, if you ingest dumps**: the OFF JSONL dump is ~13.8 GB
  compressed (13,834,448,639 bytes, verified 2026-11-30); the Open
  Library editions dump (a planned source) is ~9.2 GB. Ingest, then
  delete the source — that workflow is the point of the manifest (below).
- **No accounts, keys, or paid services.** The OFF API needs no key
  (send a User-Agent; the client does). The Go-UPC live API is
  deliberately not wired up.

## Installation

```powershell
git clone https://github.com/enonymous1/product-lookup-poc.git
cd product-lookup-poc

# Runtime only (stdlib — nothing else to install)
pip install -e .

# With dev tools (pytest, ruff, mypy)
pip install -e ".[dev]"

product-lookup --version
product-lookup lookup 3017620422003
```

The sample barcodes in `sample/barcodes.csv` (Coca-Cola, Nutella, …)
work against the live OFF API with no setup — expect some misses;
that is what `measure` is for.

## Local Development

```powershell
# Run the gates (all of them, unpiped — piping through tail masks exit codes)
python -m pytest -q        # coverage reported; CI fails under 80%
ruff check src tests scripts
ruff format --check src tests scripts
mypy src

# The frontend (from web/)
cd web
npm ci
npm test
npm run build
npm run dev        # local preview server
```

### Commands

```powershell
# One barcode (API + ingested DB; --save writes products.db + products.jsonl)
product-lookup lookup 3017620422003 --save

# Same record as Schema.org + GS1 JSON-LD
product-lookup lookup 3017620422003 --jsonld

# Backfill a CSV of barcodes
product-lookup backfill sample\barcodes.csv --download-images

# Measure before you build on a source: hit rate per source on N codes.
# A degraded (throttled) run is labelled, not trusted as a measurement.
product-lookup measure sample\barcodes.csv --limit 100 --output data\measure.csv

# GTIN tools
product-lookup gs1 3017620422003 --domain id.brand.com
product-lookup gs1 https://id.brand.com/01/03017620422003/10/LOT42?17=271231
```

### Web UI — live app and frozen site (v0.5.0)

The same tool as a Flask app on your own machine, plus a static
snapshot for GitHub Pages. The live app is the full tool (search,
ingest, edit, delete); the frozen site is read-only sample data.

```powershell
# Live UI (localhost only — it reads and writes your products.db)
pip install -e ".[web]"
product-lookup serve            # http://127.0.0.1:5000/ (probes upward if taken)
product-lookup serve --port 5099 --data-dir data

# Frozen site (seed data only — never your live database)
product-lookup freeze --out site
```

The freeze builds a scratch database from
`sample/seed_products.json` — three real products verified against
the Open Food Facts API (Nutella, Coca-Cola, Twix) plus one
clearly-labelled mock — and renders the app's pages to static HTML
with a "sample data" banner and inert forms. Edit the seed JSON to
change what the public demo shows. The Pages workflow runs the
freeze into `web/dist/app`, so the deployed site is the story site
plus the frozen app at `/app/`.

![The frozen app: sample-data banner, search over the 4-product snapshot, inert forms](docs/assets/flask-ui.png)

Localhost safety, v0.5.1: `serve` refuses non-loopback hosts, the
Flask secret is random per start (or `PRODUCT_LOOKUP_SECRET`), and
POSTs with a foreign `Origin`/`Referer` are rejected (403) — a
same-origin check, not auth. The ingest form takes a server-side
path because dumps are GBs; the operator is the person running the
localhost UI, and that path is their own file by design.

### Ingesting large files — and deleting them after

Dumps are GBs; you do not want to keep them around after ingestion.

```powershell
# 1. Ingest: checksum + size + row counts recorded, rows loaded into SQLite
product-lookup --data-dir data ingest D:\Downloads\en.openproductsfacts.org.products.csv.gz `
  --url https://static.openproductsfacts.org/data/en.openproductsfacts.org.products.csv.gz

# 2. Check the manifest — URL, size, SHA-256, rows kept
product-lookup --data-dir data manifest

# 3. Delete the big file. Products stay in products.db; history stays
#    in data/manifest.jsonl (append-only, never rewritten).
#    Or pass --delete-source-after to ingest to do it in one step.

# 4. Later, verify what is still on disk vs already reclaimed
product-lookup --data-dir data manifest --verify
```

Verified 2026-11-30 on Windows: OPF CSV 33,254 rows + OFF JSONL
4,593,374 rows ingested (SHA-256 recorded in the manifest), then
`measure sample\barcodes.csv --no-api` reads 3/5 from the ingested
database with no network — same two misses (`7613035501008`,
`400841022`) as the live-API measure. The sample's food codes answer
from the database, not the API.

Re-ingesting the same file (same SHA-256, even under a different
filename) is detected and skipped — no duplicates, no re-load.
`data/manifest.jsonl` is the history: one line per ingestion, never
rewritten. `products.db` table `ingested_sources` mirrors it, keyed
by SHA-256, so provenance travels with the database.

### Layout

```
src/product_lookup/
  schema.py            # Product dataclass + normalize + null filtering
  gs1.py               # GTIN check digits, GTIN-14, Digital Link
  pacing.py            # shared 1 req/s pacer for the live clients
  pipeline.py          # first hit wins, in priority order; cached dump index
  store.py             # SQLite + JSONL + image download
  manifest.py          # ingest provenance: URL, size, SHA-256, row counts
  measure.py           # hit-rate report on a sample
  cli.py               # lookup / backfill / measure / ingest / manifest / gs1 / serve / freeze
  web/                 # Flask live UI (app.py) + static freeze (freeze.py, seed.py)
    templates/         # Jinja templates (Light/Dark/Auto picker)
    static/            # style.css + search.js + theme.js + favicon.svg
  sources/
    local_dump.py      # OFF/OPF CSV + USDA zip + JSONL detection (offline)
    off_jsonl.py       # OFF JSONL dump reader (streaming)
    openfoodfacts.py   # OFF API v2 (live shape verified 2026-11-06)
    generic_web.py     # JSON-LD / Open Graph only
    goupc.py           # bulk-export reader (stub, no live API)
tests/                 # pytest; fixtures are tiny hand-made dumps
sample/
  barcodes.csv         # 5 sample barcodes for lookup / measure
  seed_products.json   # 4 seed products the freeze renders (3 real + 1 mock)
web/                   # Vite + TypeScript static frontend
scripts/
  measure_musicbrainz.py # measure a MusicBrainz release dump before building on it
screenshots/           # four-shot set (desktop/mobile x dark/light) + manifest.json
docs/
  assets/              # architecture.svg, web-frontend.png, flask-ui.png (real captures)
  review-2026-11-06.md # staff review: findings, fixes, open recommendations
  review-2026-12-13.md # convergence audit behind v0.7.0
  workflows.md         # each workflow/action: vendor, link, typical usage
CHANGELOG.md           # version history (v0.7.0 convergence batch is current)
```

### Conventions that matter

- **Measure before you build on a source.** `measure` on a sample
  first; a hit rate measured while throttled is a collection failure,
  not a finding. (The Nudger lesson: a 35M-row dataset that yields
  18 hits is not a source, it is a cost.)
- **Never guess a barcode.** Imports fill blanks and never overwrite
  hand-typed data; `gtin14` derives from the as-supplied barcode,
  not the zero-stripped normalized form.
- **Cross-platform by construction**: compare `Path` objects, never
  `str(Path)`; CSVs opened `newline=""`, written with
  `lineterminator="\n"`; `csv.field_size_limit` capped at
  `2**31 - 1` (Windows C-long overflow lesson).
- **No scraping of Verified by GS1** — its terms prohibit extracting
  data to build a competing registry. Generic, robots-respecting
  methods only.

## Deployment

There is no server to deploy. The two shippable pieces are the CLI
and the static site.

### The CLI (this repo)

This is a local-use POC, not a published package — there is no PyPI
release. "Deploying" it means getting it onto a machine that does
lookups:

```powershell
# On the target machine (Windows PowerShell shown; same on Linux/macOS)
git clone https://github.com/enonymous1/product-lookup-poc.git
cd product-lookup-poc
pip install -e .
product-lookup lookup 3017620422003
```

Copy `data/products.db` (plus `data/manifest.jsonl`) to move an
already-ingested catalog between machines — the dumps themselves do
not need to travel.

### The static frontend (GitHub Pages)

`web/` deploys itself on every push to `main` via
`.github/workflows/web.yml` (validate → build → deploy, separate
jobs): `npm ci` → `npm test` → `npm run build` →
`product-lookup freeze --out web/dist/app` (the interactive app,
seed data only) → upload `web/dist` as a Pages artifact → deploy.
See `docs/workflows.md` for every action's vendor, link, and role.
The site is live at
<https://enonymous1.github.io/product-lookup-poc/>, with the frozen
lookup app at `/app/`.

The site is fully static (`base: './'`, no backend, no lookup
service) — it works from any static host, not just Pages.

### Pushing this repo (maintainer steps)

Pushes are done by hand, from a fresh extraction of the release zip,
never by automation. The zip carries `.git` with `origin` preset to
this repo, so no `git remote add` step is needed:

```powershell
# Extract product-lookup-poc-git.zip to an EMPTY folder, then:
cd product-lookup-poc
git log --oneline -1          # confirm the tip is the release commit
git remote -v                 # origin is preset
git push origin main
```

Check `git ls-remote origin main` first; do not force-push if the
remote has moved. The zip is built with a Python `zipfile` walk
(never `git archive`) so it includes `.git`.

## Planned sources (evaluated 2026-11-06, not built)

Sector-specific dumps, in build order. Each one gets measured
before an adapter is built.

1. **MusicBrainz** (music) — measuring now. Core data is CC0,
   snapshots twice a week; releases carry barcode, title, artist,
   label, catalog number. The JSON dump is a *tarball* —
   `release.tar.xz`, ~23.6 GB compressed, holding one JSONL member
   `mbdump/release` (~373 GB decompressed) — not a bare `.jsonl.xz`
   as the 2026-11-06 note assumed; the Postgres `COPY` dump
   (`mbdump.tar.bz2`) is still the wrong shape for the streaming
   readers here. `scripts/measure_musicbrainz.py` streams the member
   inside the tar and counts releases with a barcode, valid-GTIN
   rate, and distinct valid barcodes (the same barcode appears on
   many reissues, so first-wins dedupe matters). Start with
   `--limit 100000` — a full run streams ~373 GB and takes hours.
   Build the adapter only if the measure is good.
2. **Open Library** (books) — second. Monthly dumps, editions
   ~9.2 GB compressed, CC0 metadata; TSV with a JSON record per
   line. ISBN-13 is already an EAN-13, but ISBN-10 needs a
   conversion (prefix 978, recompute the check digit) that
   `gs1.py` does not do yet. One edition can carry several ISBNs
   (one book, several lookup rows); OLID and ISBN do not
   cross-reference cleanly, so ISBN-only keying drops records
   with no ISBN. Covers are hotlinkable by ISBN, but a missing
   cover returns a 1×1 transparent pixel with HTTP 200 — use
   `?default=false` to get a real 404.
3. **Wikidata** (general goods) — targeted lookup only, never a
   bulk dump. Property P3962 (Global Trade Item Number) exists
   but coverage is sparse by design; the shape is a live SPARQL
   reverse lookup (`?item wdt:P3962 "<gtin14>"`) for unmatched
   codes only, with throttling marked degraded and confidence
   below 1.0. P212 (ISBN-13) overlaps Open Library; P10587
   (IFPI GTIN) is music-specific.
4. **Brocade.io / Datakick seed** — measure only. ~6,000 legacy
   records, no images, repo archived Dec 2025, licence murky,
   and the seed file may only exist in repo history (the README
   points at a dead datakick.org download).
5. **Not a source: `amazingproducer/upc-search-api`** — could not
   be verified to exist, and is a merge script over USDA + OFF,
   both already ingested here. No new data. Do not run anyone's
   shell ingest scripts blind.

Deliberately not adopted: the OFF Parquet export (drops columns,
needs `pyarrow`, breaks the stdlib-only rule) and the
`enorganic/gtin` library (duplicates the `gs1` module already
built and tested here; its only new capability, GCP extraction,
is a guess from the GTIN alone).
