# Changelog

## v0.7.0 — 2026-12-13

Convergence batch (option A from `docs/review-2026-12-13.md`):
bring the repo up to the portfolio checklist that converged after
v0.6.3, picker-only, manual screenshots.

- **CI/maintenance:** paired action bumps (checkout/setup-node/
  setup-python v7, configure-pages v6; upload/deploy-pages stay
  v5), Node 20 → 22, Python 3.13 added to the CI matrix and the
  Pages freeze, CI `permissions: contents: read` + concurrency,
  Pages split validate → build → deploy, grouped-monthly
  Dependabot (github-actions + pip + npm), `docs/workflows.md`
  with each action's vendor, link, and typical usage.
- **Theme/a11y:** Light/Dark/Auto picker on the story site and the
  Flask/frozen app — one icon button (sun/moon/half-circle, no
  visible text), labelled dropdown, checkmark + highlight, Auto
  default following the OS live, stored value is the mode, shared
  `product-lookup-theme-mode` key across both surfaces, pre-paint
  resolution. Thin themed scrollbars with stable gutter site-wide,
  `:focus-visible` rings, favicon on both surfaces, Flask skip
  link, demo input label + aria-live output.
- **Behaviour:** `serve` probes upward from the configured port
  (10 attempts) and logs the actual URL instead of failing on a
  taken port; `ingest` and `backfill` report progress on stderr
  (every 200,000 rows / 100 codes) so long runs do not look
  frozen. Final reports on stdout are unchanged.
- **Docs:** README badges (CI, Pages, MIT), layout/prerequisite/
  command truth (Node 22, Python 3.10–3.13, `scripts/`, PowerShell
  5.1-safe commands, `npm ci`), `SECURITY.md`, and a real
  four-shot screenshot set (story site + frozen app,
  desktop/mobile × dark/light) with `screenshots/manifest.json`,
  replacing the stale `web-frontend.png`.
- **Guards:** `tests/test_convergence.py` pins the action majors,
  Dependabot ecosystems, picker contract, scrollbars, port probe,
  ingest progress, and the screenshot set/manifest.

Not in this batch, by earlier decision: five palettes (picker-only
fits a story site), collapsible sidebar, screenshots CI (parked),
active-section nav highlighting.

## v0.6.4 — 2026-12-13

Frozen-app screenshot card fixed. The capture was 1280×1400 with the
app content ending around y=697, and `.app-shot img` constrained the
display width to 560px without `height: auto` — so the `height`
attribute's 1400px survived and the image rendered stretched
vertically over a tall white card. The capture is cropped to the
960×720 app column (both copies, `docs/assets/` and
`web/public/assets/`), the card now caps at 720px with
`height: auto`, the `<img>` dimensions match the file, and the asset
URL is cache-busted (`?v=0.6.4`). New `tests/test_site_assets.py`
guards the class: no duplicate `id` attributes in `web/index.html`,
declared image dimensions equal the PNG's, the two copies are
byte-identical, and the CSS keeps `height: auto`.

Also from the 2026-12-13 review (`docs/review-2026-12-13.md`):
README deployment/push instructions now match reality — the repo
and Pages site exist, the release zip carries a preset `origin`, and
"private POC" wording is corrected to local-use (the repository is
public; the tool publishes no registry).

## v0.6.3 — 2026-12-02

Timeline restyled to the AdminLTE pattern, in our own CSS — no
framework, no icon font. Vertical line, a date-group label per year
(outline pill in the event's tag colour), a solid tag-colour icon
badge sitting on the line, and an item card with header / body /
footer (tag pill in the footer); a muted terminal dot closes the
line. The old shape was a grid of cards with a coloured left border.
AdminLTE's glyphs would need Bootstrap Icons vendored for a handful
of marks, so the badges are plain colour circles and the tag pill
carries the meaning. Every colour is a theme variable (`--tag-color`
per tag), so both themes hold.

Also fixed while verifying the line: the section and its inner div
both carried `id="timeline"` (since v0.2.0), so `renderTimeline`
targeted the section and wiped the section heading, the intro
paragraph, and the `.timeline` container itself on every load — the
entries rendered only because their markup is class-based, and
neither the old grid gap nor the new line ever applied. The section
is now `id="timeline-section"`; the heading and intro are back.

## v0.6.2 — 2026-12-02

Sticky section nav on the Pages site (10 sections, ~14,000 px tall, and
the only way around was scrolling or the three hero links). Wordmark on
the left, seven short links — Verified, Quickstart, Why, Try it,
Schema, How it works, Sources — one per act; Timeline, What this is
not, and Licences stay reachable by scrolling. No JavaScript: the link
row scrolls sideways on mobile instead of a hamburger, the bar is
theme-aware through the existing light/dark variables, sections get
`scroll-margin-top` so anchors don't slide under the bar, and a skip
link jumps to `#main`. Hero links stay as the front-door shortcuts.

## v0.6.1 — 2026-12-01

Pages site update, so the site reflects what the project has proven
rather than only what it intends. New **Verified** section: OFF JSONL
4,593,374 + OPF 33,254 rows ingested, sample measure 3/5 from the
ingested database with `--no-api`, 0 rows lost after deleting the
13.8 GB source. New **Quickstart** with copy-paste commands (copy
buttons, clipboard API with a select + `execCommand` fallback) and a
**Sources** roadmap with status pills (OFF/OPF done, MusicBrainz
measuring, Open Library next, Wikidata + Brocade later). The frozen
app is now a screenshot card (`web/public/assets/flask-ui.png`, copied
from `docs/assets/`) instead of a bare text link. The site is now
system-aware light/dark (`prefers-color-scheme`, `color-scheme: light
dark`) per the standing theming rule — it was dark-only before.

## v0.6.0 — 2026-12-01

MusicBrainz, measured first (review option D, after the #2 data
proof): `scripts/measure_musicbrainz.py` streams a MusicBrainz JSON
release dump without extracting it and reports releases with a
barcode, valid-GTIN rate, distinct valid barcodes, and sample rows.
Verified facts, corrected from the 2026-11-06 plan: the JSON dump is
a *tarball* — `release.tar.xz`, ~23.6 GB compressed, holding one
JSONL member `mbdump/release` (~373 GB decompressed), snapshots
twice weekly, core data CC0. The script opens the member inside the
tar (also accepts plain `.jsonl[.xz|.gz]`), streams with `lzma` /
`gzip` / `tarfile` (stdlib only), validates barcodes with the
existing `gs1.is_valid_gtin`, prints progress to stderr every
200,000 lines, and takes `--limit` — start with 100,000 releases,
since a full run streams ~373 GB and takes hours. 5 new tests
(tar.xz / .jsonl / .jsonl.gz fixtures, bad lines, `--limit`, CLI);
the script was also run against a Range-fetched head of the live
dump (3 records, 2 valid barcodes, artists extracted).

## v0.5.3 — 2026-12-01

Second real bug from the #2b verification, same class as v0.5.2
(a path that was never exercised against real ingested data):
`measure` never consulted the ingested SQLite database. `cmd_measure`
did not pass a `db_path` and `measure()` had no such parameter, so
`measure --no-api` on a database holding 4,593,374 rows reported
0/5 — it only ever checked live dump files (none passed) + the API.
The earlier 3/5 sample measures were API-only hits; the database
was never measured at all. `measure()` now takes `db_path` and
`cmd_measure` passes `_db_path(args)`, matching `cmd_lookup` and
`cmd_backfill`. Regression test `test_measure_consults_ingested_db`
pins a DB hit with the API off, and a miss without the `db_path`.

## v0.5.2 — 2026-11-30

One real bug, caught by the first big ingest on the Windows box
(#2b): `detect_format` read only the first 8192 chars of a dump
before sniffing its shape. A real OFF JSONL record runs ~33 KB, so
the truncated first line never parsed as JSON and a valid 13.8 GB
dump raised `DumpError: Dump starts with JSON but no 'code' field`
— even though the record does carry `code`, past the old window.
`detect_format` now reads the whole first non-blank line (one
record, the same unit the streaming readers handle); `is_off_jsonl`
already read full lines and needed no change. Regression test
`test_jsonl_long_first_line_detects` pins a `code` key past 8192
chars, and the fix was verified against a Range-fetched head of
the live dump (`detect_format` → `off_jsonl`).

Also in this commit: the OPF dump URL in the README used the wrong
host (`static.openfoodfacts.org` → 404); the dumps live on
`static.openproductsfacts.org` (verified 200, 6,660,420 bytes).

## v0.5.1 — 2026-11-30

Small fix batch from the 2026-11-30 review of v0.5.0 (see
`~/workspace/your_files/product-lookup-poc-review-2026-11-30.md`).
No new sources, no behaviour change to lookups.

- **Flask safety (web/app.py):** secret key is now random per start
  (or `PRODUCT_LOOKUP_SECRET`), porting the voice-generator pattern;
  POSTs with a foreign `Origin`/`Referer` are rejected (403) — a
  same-origin check, not auth. The ingest form's server-side path is
  documented as the operator's own file, by design.
- **Freeze (web/freeze.py):** pages through the whole products table
  instead of silently dropping rows past 1,000; link rewriting now
  handles single-quoted attributes too.
- **GS1 conformance fixture:** `tests/fixtures/gs1_conformance.json`
  is consumed by both `tests/test_gs1.py` and `web/src/gs1.test.ts`,
  so a change to one implementation fails the other's tests. Two
  divergences fixed on the TS side and pinned: repeated query keys
  keep the first value, and `!'()*` are percent-encoded in path and
  query (Python `quote(safe='')` / `urlencode` behaviour).
- **`runs` table dropped:** created in v0.1.0, never written to by
  anything; measure/backfill already report to stdout (+ optional
  CSV). Existing databases keep their empty table harmlessly.
- **`verify_manifest` source of truth decided:** `manifest.jsonl` is
  append-only history; `products.db` `ingested_sources` is the
  current-status mirror, and `--verify` / `?verify=1` now writes the
  corrected status into the DB (the JSONL line is untouched).
- **Version single source of truth:** `__version__` in
  `product_lookup/__init__.py` is the only spelling — `pyproject.toml`
  reads it dynamically, `web/package.json` and the site footer match
  it, and `tests/test_version.py` pins all three at 0.5.1. Public
  wording aligned: the repository is public, the tool runs locally
  and publishes no registry.
- **Ruff `S` (bandit) enabled:** caught a real issue — `generic_web`
  fetched a caller-supplied URL with no scheme check; it now accepts
  http(s) only (same check in `robots_allowed`). `S101` ignored in
  tests, where asserts are the mechanism. `S310` noqas on the
  remaining `urlopen` calls state why each URL is safe (OFF constant;
  schema-validated image URL).
- **Coverage reporting:** `pytest-cov` in the dev extra, coverage on
  every run, CI fails under 80% (measured 82% at v0.5.1 — the gap is
  CLI parser branches and live network paths). New `tests/test_cli.py`
  and `tests/test_openfoodfacts.py` lifted coverage from 75%.
- **Pages workflow:** `upload-pages-artifact` v3 → v5,
  `deploy-pages` v4 → v5.
- **Docs/visuals refreshed:** `architecture.svg` now shows the Flask
  live UI + freeze; `web-frontend.png` re-captured from the rebuilt
  site; new `flask-ui.png` (frozen app, real capture).

## v0.5.0 — 2026-11-13

Flask live UI (`product-lookup serve`, localhost only) + seed-only
freeze for GitHub Pages (`product-lookup freeze`). 61 Python tests,
6 Vitest.

## v0.4.1 — 2026-11-06

Staff review fixes: cached dump index, closed SQLite connections,
single `USER_AGENT`, shared `Pacer`, public `Throttled`, typed
`goupc` iterator, real-calendar YYMMDD validation, README rewrite,
architecture diagram + frontend screenshot.

## v0.4.0 — 2026-11-06

OFF JSONL dump reader; `gtin14` derives from the as-supplied
barcode, not the zero-stripped normalized form.

## v0.3.0 — 2026-11-06

Schema v2.1 dynamic layer + Schema.org / GS1 JSON-LD export.

## v0.2.0 — 2026-11-06

GS1 identity layer (GTIN-14, Digital Link) + static Vite/TS
frontend.

## v0.1.0 — 2026-11-06

Schema-first barcode lookup, sources, pipeline, SQLite+JSONL
store, measure harness.
