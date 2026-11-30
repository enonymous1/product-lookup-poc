"""Live web UI for product-lookup-poc (Flask, localhost only).

Started by ``product-lookup serve``. Same data, same pipeline as the
CLI — this is a second interface, not a second implementation:
lookups go through ``pipeline.lookup``, ingests through
``manifest.ingest_dump``, persistence through ``store``.

Routes:
- ``GET /`` — search a barcode (live pipeline), recent products.
- ``GET /products`` — paginated list, filterable by name/barcode.
- ``GET /product/<barcode>`` — detail + edit form + delete.
- ``POST /product/<barcode>/save`` — save a live-lookup result.
- ``GET/POST /ingest`` — ingest a dump file by server-side path.
- ``GET /manifest`` — ingest history (``?verify=1`` re-checks disk).
- ``GET /api/lookup/<code>`` and ``GET /api/products`` — JSON.

Localhost only by design: the CLI refuses to bind a non-loopback
address, because this app can read and write your products.db.

The frozen site (``web/freeze.py``) renders these same templates
through the test client with ``FROZEN`` set: forms go inert and a
banner says so. Nothing here branches on FROZEN except the base
template's banner and the search form (frozen pages search the
``products.json`` snapshot with ``static/search.js`` instead).
"""

from __future__ import annotations

import os
import secrets
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from product_lookup import gs1
from product_lookup.manifest import (
    IngestedSource,
    ingest_dump,
    load_manifest,
    verify_manifest,
)
from product_lookup.pipeline import lookup as pipeline_lookup
from product_lookup.schema import normalize_barcode
from product_lookup.store import (
    count_products,
    delete_product,
    list_products,
    lookup_db,
    open_db,
    upsert,
)

PAGE_SIZE = 25


@dataclass
class WebConfig:
    """Everything the UI needs to know about the data directory."""

    data_dir: Path = Path("data")
    host: str = "127.0.0.1"
    port: int = 5000
    # Offline mode skips the live OFF API (tests, or a box with no net).
    offline: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "products.db"

    @property
    def manifest_path(self) -> Path:
        return self.data_dir / "manifest.jsonl"


def create_app(config: WebConfig | None = None) -> Flask:
    """App factory (the project's Flask convention)."""
    cfg = config or WebConfig()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    # Random per start (or PRODUCT_LOOKUP_SECRET when set): the old
    # constant was committed to a public repo, so anyone could forge
    # session content. Sessions only carry flash messages, which are
    # set and read within one request cycle, so a per-start key costs
    # nothing. Same pattern as voice-generator.
    app.secret_key = os.environ.get("PRODUCT_LOOKUP_SECRET") or secrets.token_hex(32)
    app.config["FROZEN"] = False
    app.plp_config = cfg  # type: ignore[attr-defined]

    @app.before_request
    def _check_origin() -> None:
        """Reject cross-site POSTs (localhost CSRF).

        The UI binds localhost with no auth, so a malicious page
        visited while the server runs could otherwise auto-submit a
        form POST to /product/<code>/edit, /delete, or /ingest.
        Same-origin requests carry an Origin (or Referer) naming this
        host; a present-but-foreign one is rejected. Requests with
        neither header (curl, some clients) are allowed — there is
        nothing to compare — so this is a same-origin check, not
        authentication.
        """
        if request.method != "POST":
            return None
        origin = request.headers.get("Origin") or request.headers.get("Referer")
        if not origin:
            return None
        if urlparse(origin).netloc != request.host:
            abort(403)
        return None

    def _conn() -> sqlite3.Connection:
        return open_db(cfg.db_path)

    @app.get("/")
    def index() -> str | Response:
        query = (request.args.get("q") or "").strip()
        product = None
        degraded = False
        missed = False
        if query:
            conn = _conn()
            try:
                product = lookup_db(conn, normalize_barcode(query))
            finally:
                conn.close()
            if product is None:
                product, degraded = pipeline_lookup(
                    query, use_openfoodfacts=not cfg.offline, db_path=cfg.db_path
                )
                if product is None:
                    missed = True
        conn = _conn()
        try:
            recent = list_products(conn, limit=10)
            total = count_products(conn)
        finally:
            conn.close()
        return render_template(
            "index.html",
            query=query,
            product=product,
            degraded=degraded,
            missed=missed,
            recent=recent,
            total=total,
        )

    @app.get("/products")
    def products() -> str | Response:
        query = (request.args.get("q") or "").strip()
        try:
            page = max(1, int(request.args.get("page", "1")))
        except ValueError:
            page = 1
        conn = _conn()
        try:
            rows = list_products(conn, limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE, query=query)
            total = count_products(conn, query=query)
        finally:
            conn.close()
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        return render_template(
            "products.html", products=rows, query=query, page=page, pages=pages, total=total
        )

    @app.get("/product/<code>")
    def product_detail(code: str) -> str | Response:
        conn = _conn()
        try:
            product = lookup_db(conn, normalize_barcode(code))
        finally:
            conn.close()
        if product is None:
            # Not in the DB yet: try the live pipeline and offer save.
            found, degraded = pipeline_lookup(
                code, use_openfoodfacts=not cfg.offline, db_path=cfg.db_path
            )
            if found is None:
                abort(404)
            return render_template("product.html", product=found, in_db=False, degraded=degraded)
        return render_template("product.html", product=product, in_db=True, degraded=False)

    @app.post("/product/<code>/save")
    def product_save(code: str) -> str | Response:
        found, _ = pipeline_lookup(code, use_openfoodfacts=not cfg.offline, db_path=cfg.db_path)
        if found is None:
            abort(404)
        conn = _conn()
        try:
            upsert(conn, found)
        finally:
            conn.close()
        flash(f"Saved {found.name} ({found.barcode}).")
        return redirect(url_for("product_detail", code=found.barcode_normalized))

    @app.post("/product/<code>/edit")
    def product_edit(code: str) -> str | Response:
        conn = _conn()
        try:
            product = lookup_db(conn, normalize_barcode(code))
            if product is None:
                abort(404)
            # Hand-edits fill blanks the sources left, never overwrite
            # the identity layer: barcode / GTIN / source stay as stored.
            updated = replace(
                product,
                name=(request.form.get("name") or product.name).strip(),
                brand=(request.form.get("brand") or "").strip(),
                description=(request.form.get("description") or "").strip(),
                category=(request.form.get("category") or "").strip(),
            )
            upsert(conn, updated)
        finally:
            conn.close()
        flash(f"Updated {updated.name}.")
        return redirect(url_for("product_detail", code=product.barcode_normalized))

    @app.post("/product/<code>/delete")
    def product_delete(code: str) -> str | Response:
        conn = _conn()
        try:
            removed = delete_product(conn, normalize_barcode(code))
        finally:
            conn.close()
        if not removed:
            abort(404)
        flash(f"Deleted {code}.")
        return redirect(url_for("products"))

    @app.route("/ingest", methods=["GET", "POST"])
    def ingest() -> str | Response:
        entry: IngestedSource | None = None
        was_new = False
        error = ""
        if request.method == "POST":
            # Server-side path, not an upload: dumps are GBs, and the
            # operator is the person running this localhost UI — the
            # path they type (and --delete-source-after on it) is
            # their own file, by design. The Origin check above is
            # what stops another site from submitting this form.
            dump_path = Path((request.form.get("dump_file") or "").strip())
            url = (request.form.get("url") or "").strip()
            delete_after = request.form.get("delete_source_after") == "on"
            if not dump_path.exists():
                error = f"File not found: {dump_path}"
            else:
                try:
                    entry, was_new = ingest_dump(
                        dump_path,
                        data_dir=cfg.data_dir,
                        url=url,
                        delete_source_after=delete_after,
                    )
                except Exception as exc:  # a bad dump must show, not crash the page
                    error = f"Ingest failed: {exc}"
        return render_template("ingest.html", entry=entry, was_new=was_new, error=error)

    @app.get("/manifest")
    def manifest() -> str | Response:
        verify = request.args.get("verify") == "1"
        entries = (
            verify_manifest(cfg.manifest_path, cfg.db_path)
            if verify
            else load_manifest(cfg.manifest_path)
        )
        return render_template("manifest.html", entries=entries, verify=verify)

    @app.get("/api/lookup/<code>")
    def api_lookup(code: str) -> Response | tuple[Response, int]:
        product, degraded = pipeline_lookup(
            code, use_openfoodfacts=not cfg.offline, db_path=cfg.db_path
        )
        if product is None:
            return jsonify({"found": False, "degraded": degraded}), 404
        return jsonify({**product.to_dict(), "degraded": degraded})

    @app.get("/api/products")
    def api_products() -> str | Response:
        try:
            limit = min(200, max(1, int(request.args.get("limit", "50"))))
        except ValueError:
            limit = 50
        conn = _conn()
        try:
            rows = list_products(conn, limit=limit)
        finally:
            conn.close()
        return jsonify([row.to_dict() for row in rows])

    @app.context_processor
    def _inject_gs1() -> dict[str, Any]:
        # Templates show the canonical GTIN-14 next to each barcode.
        return {"gtin14": gs1.to_gtin14}

    @app.context_processor
    def _inject_seed_count() -> dict[str, Any]:
        # Only the frozen site sets SEED_COUNT; the live app shows 0,
        # and the banner / frozen search that use it never render live.
        return {"seed_count": app.config.get("SEED_COUNT", 0)}

    return app
