# product-lookup-poc

Private proof of concept: **barcode in, schematized product record out**
— name, brand, description, image. Stdlib only, no server, everything
stays in `./data` on your own machine.

There is also a static frontend in `web/` — the GS1 story, the schema
v2 reference, and a live GS1 Digital Link parser demo. It is a story
and a reference, not a lookup service: the lookup stays in this CLI,
locally. See `web/README.md`.

## The schema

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
  "fetched_at": "2026-11-06T…",
  "confidence": 1.0,
  "degraded": false
}
```

Sources never invent a field and never pass a null through — nulls and
blanks are filtered at the schema boundary, and a record that violates
its invariants (bad confidence, non-http URL, no digits in the barcode)
raises instead of being written.

## Schema v2: GS1 identity layer

On top of the metadata fields above, every record now carries an
identity layer (`src/product_lookup/gs1.py`):

- `gtin14` — canonical key: any valid GTIN-8 / UPC-A / EAN-13 /
  GTIN-14, left-padded to 14 digits, check digit validated with the
  GS1 Mod-10 algorithm. An 11-digit UPC (check digit stripped
  upstream) is reconstructed first.
- `gtin_format` — `EAN-8` | `UPC-A` | `EAN-13` | `GTIN-14`.
- `digital_link_uri` — **derived** from `gtin14` + `resolver_domain`,
  never the primary key. A resolver can move; a GTIN cannot.
- `resolver_domain`, `batch_lot` (AI 10), `serial_number` (AI 21),
  `expiry_date` (AI 17, YYMMDD as printed).

Try it: `product-lookup gs1 3017620422003 --domain id.brand.com`, or
`product-lookup gs1 https://id.brand.com/01/03017620422003/10/LOT42?17=271231`
to parse a Digital Link back into its Application Identifiers. The
same logic lives in TypeScript in `web/src/gs1.ts`, tested against
the Python side.

The Digital Link is an addressing grammar, not a product schema:
it says where a product resolves, not what it is. Name, brand, and
image still come from OFF / OPF / USDA — never from a gated GS1
registry.

## Schema v2.1: dynamic layer + JSON-LD export

Rigid core columns stay rigid. Category-specific data lives in a
dynamic layer, exported as Schema.org `Product` + GS1 Web
Vocabulary JSON-LD (`product-lookup lookup <barcode> --jsonld`):

- `properties` — `additionalProperty` entries (`PropertyValue`:
  name/value/unit). Names are canonicalized through a small alias
  table ("storage" → "Storage Capacity", "colour" → "Color"); units
  use UN/CEFACT Rec 20 codes where one exists (Inches → `INH`,
  g → `GRM`), otherwise `unitText` only — no invented codes.
- `links` — `gs1:hasLink` entries: a prefixed `linkType`
  (`gs1:pip`, `gs1:instructions`, …) plus an http(s) URL. Verify a
  new term at `gs1.org/voc` before adopting it.
- `category` (a GPC brick code when known), `sku` (seller-specific,
  never a key), `mpn`, `updated_at` (stamped on re-write;
  `fetched_at` stays as created_at).

Stored in SQLite as JSON text (`properties_json`, `links_json` —
SQLite has no JSONB; `json_extract()` covers what this POC needs).
The generic-web extractor maps a page's JSON-LD
`additionalProperty` / `sku` / `mpn` / `category` straight through.
`to_dict()` stays the flat canonical record; `to_jsonld()` is an
export view that omits empty fields, so legacy JSON parsers can
read `gtin14` and `name` while ignoring `@context`.

## OFF JSONL dump reader (v0.4.0)

The CSV dump is a flat table; the JSONL export is the same OFF data
as structured objects, one per line, published nightly at
`https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz`
(~13.4 GB compressed, verified 2026-11-06). `ingest`, `lookup`,
`measure` and `backfill` all accept it — detected by shape, not
filename — and it maps onto the v2.1 dynamic layer instead of being
flattened away:

- `product_name` / `brands` / `generic_name` → name / brand /
  description; `image_front_url` → image; `url` → source_url.
- `categories` → `category` (first token, language tag stripped:
  `en:Spreads` → `Spreads`).
- properties: `nutriscore_grade` → "Nutri-Score" (A–E only),
  `quantity` → "Quantity".
- Deliberately not mapped: `nutriments` (hundreds of keys, needs
  its own schema decision) and the `*_tags` / `*_hierarchy` fields.

Two live-data catches, both fixed and regression-tested: the dump
literally contains the placeholder strings `"null"` (categories)
and `"unknown"` (nutriscore_grade) — both are dropped as missing,
never stored. And codes with leading zeros (`0000101209159`)
normalized to 9 digits, which cannot be a GTIN — the identity
layer now derives `gtin14` / `gtin_format` from the as-supplied
barcode, where the full length survives. The Parquet export stays
out: it drops columns and needs `pyarrow`, which breaks the
stdlib-only rule.

## Source priority

1. **Ingested SQLite** (`data/products.db`) — dumps you already ingested.
   This is what makes deleting the big files safe.
2. **Local dumps** (`--dump`, repeatable, first file wins) — OpenFoodFacts /
   Open Products Facts CSV (`.gz` ok) and USDA FoodData Central zips.
   Downloaded once by hand, parsed locally, no key, no rate limit.
3. **OpenFoodFacts API** — free, no key, food-only, no pricing. 1 req/s,
   pacing inside the client. A 429 marks the run `degraded`.
4. **Generic web** (`lookup <barcode> --url <page>`) — JSON-LD `Product`
   and Open Graph tags only. No per-site selectors, no login, no evasion.
   `robots.txt` is checked first; a disallow is a miss. Use only on pages
   whose terms allow personal automated access.
5. **Go-UPC bulk** — stub only. The API ($74.95/mo) is not wired up;
   the bulk path reads a hand-downloaded bulk-export CSV. No key stored.

## Ingesting large files — and deleting them after

This is the part that saves disk. Dumps are GBs; you do not want to
keep them around after ingestion.

```powershell
# 1. Ingest: checksum + size + row counts recorded, rows loaded into SQLite
product-lookup --data-dir data ingest D:\Downloads\en.openproductsfacts.org.products.csv.gz `
  --url https://static.openfoodfacts.org/data/en.openproductsfacts.org.products.csv.gz

# 2. Check the manifest — URL, size, SHA-256, rows kept
product-lookup --data-dir data manifest

# 3. Delete the big file. Products stay in products.db; history stays
#    in data/manifest.jsonl (append-only, never rewritten).
#    Or pass --delete-source-after to ingest to do it in one step.

# 4. Later, verify what is still on disk vs already reclaimed
product-lookup --data-dir data manifest --verify
```

Re-ingesting the same file (same SHA-256, even under a different
filename) is detected and skipped — no duplicates, no re-load.
Re-downloading from the recorded URL later and ingesting again is
also a no-op for the same reason.

`data/manifest.jsonl` is the history: one line per ingestion, never
rewritten. `products.db` table `ingested_sources` mirrors it, keyed
by SHA-256, so provenance travels with the database.

## Commands

```powershell
pip install -e ".[dev]"

# One barcode (API + ingested DB; --save writes products.db + products.jsonl)
product-lookup lookup 3017620422003 --save

# Backfill a CSV of barcodes
product-lookup backfill sample\barcodes.csv --download-images

# Measure before you build on a source: hit rate per source on N codes.
# A degraded (throttled) run is labelled, not trusted as a measurement.
product-lookup measure sample\barcodes.csv --limit 100 --output data\measure.csv

# Ingest + manifest (see above)
product-lookup ingest <dump-file> [--url URL] [--delete-source-after]
product-lookup manifest [--verify]
```

`sample/barcodes.csv` has 5 sample barcodes (Coca-Cola, Nutella, …) to
try `lookup` / `measure` against the live OFF API — expect some
misses; that is what `measure` is for.

## Layout

```
src/product_lookup/
  schema.py            # Product dataclass + normalize + null filtering
  pipeline.py          # first hit wins, in priority order
  store.py             # SQLite + JSONL + image download
  manifest.py          # ingest provenance: URL, size, SHA-256, row counts
  measure.py           # hit-rate report on a sample
  cli.py               # lookup / backfill / measure / ingest / manifest
  sources/
    local_dump.py      # OFF/OPF CSV + USDA zip (offline)
    openfoodfacts.py   # OFF API v2 (live shape verified 2026-11-06)
    generic_web.py     # JSON-LD / Open Graph only
    goupc.py           # bulk-export reader (stub, no live API)
tests/                 # pytest; fixtures are tiny hand-made dumps
```

## What this is not

- Not a retailer scraper. Live scraping is the last adapter, generic
  markup only, robots-respecting, and off by default.
- Not a pricing source. OFF/OPF/USDA carry no retail prices; pricing
  belongs in the inventory layer, as in the 208-scan dashboard.
- Not a public service. Private POC, local data only.

## Planned sources (evaluated 2026-11-06, not built)

Sector-specific dumps, in build order. Each one gets measured
before an adapter is built — the Nudger lesson: a 35M-row dataset
that yields 18 hits is not a source, it is a cost.

1. **MusicBrainz** (music) — next. Core dump `mbdump.tar.bz2` is
   CC0, snapshots twice a week; releases carry barcode, title,
   artist, label, catalog number. Prefer the JSON dumps (JSONL,
   xz-compressed, one file per entity type) over the Postgres
   `COPY` dump — they fit the streaming readers here. Measure
   first: count releases with a barcode; the same barcode can
   appear on multiple reissues, so first-wins dedupe matters.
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
