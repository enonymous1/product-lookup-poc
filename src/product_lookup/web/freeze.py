"""Freeze the live web UI to a static site for GitHub Pages.

``product-lookup freeze`` renders the Flask app's pages to plain HTML
files in an output directory (default ``site/``), so the public site
is a snapshot of the living tool instead of hand-maintained HTML that
drifts from it. Mirrors the voice-generator freeze: same test-client
render, same link rewriting, same FROZEN banner, same inert forms.

Seed data, not the live database: the freeze builds a scratch data
directory from ``sample/seed_products.json`` (a handful of hand-checked
products) and renders that. A real products.db can hold hundreds of
thousands of rows — freezing it would write one HTML file per product
and a multi-megabyte search snapshot. The live database is never read
and never written by a freeze; edit the seed JSON to change what the
public demo shows.

What the frozen site contains:
- index.html, products.html, manifest.html, ingest.html (forms inert),
  one product-<barcode>.html per seed product,
- products.json — a slim snapshot (barcode, name, brand, GTIN-14,
  category) that the frozen search box filters client-side
  (``static/search.js``); the live app searches server-side instead,
- style.css, search.js, theme.js, favicon.svg from the Flask
  static directory.

Every frozen page carries the FROZEN banner: sample data, read-only,
run ``product-lookup serve`` for the live app.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import TypedDict

from product_lookup.web.app import WebConfig, create_app
from product_lookup.web.seed import build_seed_data_dir


class FreezeResult(TypedDict):
    """What a freeze returns: output dir, files written, products frozen."""

    out: Path
    files: list[str]
    products: int


#: Rows read per page while freezing; the freeze pages through the
#: whole table instead of capping at a fixed total (v0.5.1).
FREEZE_PAGE_SIZE = 500

# Routes the freeze renders, and the file each becomes.
ROUTES = {
    "/": "index.html",
    "/products": "products.html",
    "/manifest": "manifest.html",
    "/ingest": "ingest.html",
}

# Double- and single-quoted attributes: a single-quoted href would
# otherwise survive the rewrite silently (templates use double quotes
# today, but the freeze should not depend on that).
_ATTR_RE = re.compile(r"""(href|src|action)=(["'])(/[^"']*)\2""")


def _rewrite_links(html: str, product_files: dict[str, str]) -> str:
    """Rewrite absolute links in fetched HTML to relative file names.

    ``/product/<code>`` becomes ``product-<code>.html`` (the file the
    freeze wrote for that product); form actions become ``#`` because
    a frozen form cannot post anywhere.
    """

    def replace(match: re.Match[str]) -> str:
        attr, quote, path = match.group(1), match.group(2), match.group(3)
        if attr == "action":
            return f"{attr}={quote}#{quote}"  # frozen forms are inert
        if path in ROUTES:
            return f"{attr}={quote}{ROUTES[path]}{quote}"
        if path in product_files:
            return f"{attr}={quote}{product_files[path]}{quote}"
        if path.startswith("/static/"):
            return f"{attr}={quote}{path[len('/static/') :]}{quote}"
        return match.group(0)  # anything else: leave alone

    return _ATTR_RE.sub(replace, html)


def freeze_app(data_dir: Path, out_dir: str | Path, *, seed_count: int) -> FreezeResult:
    """Render the Flask app at ``data_dir`` to static files in ``out_dir``.

    Returns ``{"out", "files", "products"}``. The app is built fresh
    here (never the running server), with the FROZEN banner flags set.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    app = create_app(WebConfig(data_dir=data_dir, offline=True))
    app.config["FROZEN"] = True
    app.config["SEED_COUNT"] = seed_count
    client = app.test_client()

    files: list[str] = []
    product_files: dict[str, str] = {}
    conn_products: list[dict[str, str]] = []
    from product_lookup.store import list_products, open_db

    conn = open_db(data_dir / "products.db")
    try:
        # Page through every row: the old limit=1000 silently dropped
        # any product past the thousandth from the frozen site.
        rows = []
        offset = 0
        while True:
            batch = list_products(conn, limit=FREEZE_PAGE_SIZE, offset=offset)
            if not batch:
                break
            rows.extend(batch)
            offset += len(batch)
    finally:
        conn.close()
    for product in rows:
        filename = f"product-{product.barcode_normalized}.html"
        product_files[f"/product/{product.barcode_normalized}"] = filename
        conn_products.append(
            {
                "barcode": product.barcode,
                "barcode_normalized": product.barcode_normalized,
                "name": product.name,
                "brand": product.brand,
                "gtin14": product.gtin14,
                "category": product.category,
            }
        )

    # The search snapshot first: index.html's frozen search fetches it.
    (out / "products.json").write_text(
        json.dumps(conn_products, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    files.append("products.json")

    for route, filename in ROUTES.items():
        resp = client.get(route)
        if resp.status_code != 200:
            raise ValueError(f"freeze: {route} returned {resp.status_code}")
        html = _rewrite_links(resp.get_data(as_text=True), product_files)
        (out / filename).write_text(html, encoding="utf-8")
        files.append(filename)

    for product in rows:
        route = f"/product/{product.barcode_normalized}"
        resp = client.get(route)
        if resp.status_code != 200:
            raise ValueError(f"freeze: {route} returned {resp.status_code}")
        html = _rewrite_links(resp.get_data(as_text=True), product_files)
        filename = product_files[route]
        (out / filename).write_text(html, encoding="utf-8")
        files.append(filename)

    # Flask static assets, from the package's static directory.
    static_dir = Path(__file__).resolve().parent / "static"
    for name in ("style.css", "search.js", "theme.js", "favicon.svg"):
        shutil.copyfile(static_dir / name, out / name)
        files.append(name)

    return {"out": out, "files": sorted(set(files)), "products": len(rows)}


def freeze_seed(out_dir: str | Path, *, seed_file: Path | None = None) -> FreezeResult:
    """Freeze the seed dataset to a static site at ``out_dir``.

    Builds a scratch data directory from the seed file in a temp dir
    (deleted afterwards) — the real data directory is never touched.
    Returns ``{"out", "files", "products"}``.
    """
    out = Path(out_dir)
    tmp = Path(tempfile.mkdtemp(prefix="product-lookup-freeze-"))
    try:
        work = tmp / "data"
        products = build_seed_data_dir(work, seed_file)
        result = freeze_app(work, out, seed_count=len(products))
        return result
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
