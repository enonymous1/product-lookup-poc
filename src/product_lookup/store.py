"""Local persistence: SQLite + JSONL + downloaded images.

Everything stays on disk under ``--data-dir`` (default
``./data``). No server, no cloud. Paths are ``pathlib.Path`` objects
compared as paths, never as rendered strings, so Windows backslashes
cannot break an equality check.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from product_lookup import USER_AGENT
from product_lookup.schema import Product

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS products (
    barcode_normalized TEXT PRIMARY KEY,
    barcode TEXT NOT NULL,
    name TEXT NOT NULL,
    brand TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    image_local_path TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    gtin14 TEXT NOT NULL DEFAULT '',
    gtin_format TEXT NOT NULL DEFAULT '',
    digital_link_uri TEXT NOT NULL DEFAULT '',
    resolver_domain TEXT NOT NULL DEFAULT '',
    batch_lot TEXT NOT NULL DEFAULT '',
    serial_number TEXT NOT NULL DEFAULT '',
    expiry_date TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    sku TEXT NOT NULL DEFAULT '',
    mpn TEXT NOT NULL DEFAULT '',
    properties_json TEXT NOT NULL DEFAULT '[]',
    links_json TEXT NOT NULL DEFAULT '[]',
    fetched_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL,
    degraded INTEGER NOT NULL DEFAULT 0
);
-- No `runs` table (dropped in v0.5.1): it was created from v0.1.0
-- and never written to by anything. measure/backfill already report
-- to stdout (measure also writes an optional CSV), so there is no
-- reader for a runs table and no reason to add DB writes to a
-- read-only measure. Databases created before v0.5.1 keep their
-- empty runs table harmlessly; new ones simply do not create it.
-- Provenance mirror of data/manifest.jsonl (see manifest.py).
-- Keyed by SHA-256, so re-ingesting the same file is a no-op and so
-- the history survives even after the big source file is deleted.
CREATE TABLE IF NOT EXISTS ingested_sources (
    sha256 TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    filename TEXT NOT NULL,
    path TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    rows_seen INTEGER NOT NULL DEFAULT 0,
    rows_kept INTEGER NOT NULL DEFAULT 0,
    ingested_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'present'
);
"""


#: Schema-v2 columns added after v0.1.0; existing databases gain them
#: via ALTER TABLE so an old products.db keeps working.
_V2_COLUMNS = (
    ("gtin14", "TEXT NOT NULL DEFAULT ''"),
    ("gtin_format", "TEXT NOT NULL DEFAULT ''"),
    ("digital_link_uri", "TEXT NOT NULL DEFAULT ''"),
    ("resolver_domain", "TEXT NOT NULL DEFAULT ''"),
    ("batch_lot", "TEXT NOT NULL DEFAULT ''"),
    ("serial_number", "TEXT NOT NULL DEFAULT ''"),
    ("expiry_date", "TEXT NOT NULL DEFAULT ''"),
    # Schema v2.1: dynamic layer stored as JSON text (SQLite has no
    # JSONB; json_extract() covers the queries this POC needs).
    ("category", "TEXT NOT NULL DEFAULT ''"),
    ("sku", "TEXT NOT NULL DEFAULT ''"),
    ("mpn", "TEXT NOT NULL DEFAULT ''"),
    ("properties_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("links_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("updated_at", "TEXT NOT NULL DEFAULT ''"),
)


def open_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA_SQL)
    existing = {row[1] for row in conn.execute("PRAGMA table_info(products)")}
    for name, ddl in _V2_COLUMNS:
        if name not in existing:
            conn.execute(f"ALTER TABLE products ADD COLUMN {name} {ddl}")
    conn.commit()
    return conn


def upsert(conn: sqlite3.Connection, product: Product) -> bool:
    """Insert a product, or replace the stored row on re-ingest.

    First source wins across a single pipeline run is enforced by
    the pipeline (it stops at the first hit); this upsert is the
    second guard for re-runs: a nameless record never overwrites
    a named one, so a failed re-fetch cannot blank a good row.
    """
    if not product.name:
        return False
    # updated_at stamps only a *re-write* of an existing row; a fresh
    # insert keeps the product's own timestamp, so a round-trip
    # lookup returns exactly the record that was stored.
    exists = (
        conn.execute(
            "SELECT 1 FROM products WHERE barcode_normalized = ?",
            (product.barcode_normalized,),
        ).fetchone()
        is not None
    )
    stored = (
        replace(product, updated_at=datetime.now(timezone.utc).isoformat()) if exists else product
    )
    conn.execute(
        """
        INSERT INTO products
            (barcode_normalized, barcode, name, brand, description,
             image_url, image_local_path, source, source_url,
             gtin14, gtin_format, digital_link_uri, resolver_domain,
             batch_lot, serial_number, expiry_date,
             category, sku, mpn, properties_json, links_json,
             fetched_at, updated_at, confidence, degraded)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(barcode_normalized) DO UPDATE SET
            barcode=excluded.barcode, name=excluded.name,
            brand=excluded.brand, description=excluded.description,
            image_url=excluded.image_url,
            image_local_path=excluded.image_local_path,
            source=excluded.source, source_url=excluded.source_url,
            gtin14=excluded.gtin14, gtin_format=excluded.gtin_format,
            digital_link_uri=excluded.digital_link_uri,
            resolver_domain=excluded.resolver_domain,
            batch_lot=excluded.batch_lot,
            serial_number=excluded.serial_number,
            expiry_date=excluded.expiry_date,
            category=excluded.category, sku=excluded.sku, mpn=excluded.mpn,
            properties_json=excluded.properties_json,
            links_json=excluded.links_json,
            fetched_at=excluded.fetched_at,
            updated_at=excluded.updated_at,
            confidence=excluded.confidence, degraded=excluded.degraded
        """,
        (
            stored.barcode_normalized,
            stored.barcode,
            stored.name,
            stored.brand,
            stored.description,
            stored.image_url,
            stored.image_local_path,
            stored.source,
            stored.source_url,
            stored.gtin14,
            stored.gtin_format,
            stored.digital_link_uri,
            stored.resolver_domain,
            stored.batch_lot,
            stored.serial_number,
            stored.expiry_date,
            stored.category,
            stored.sku,
            stored.mpn,
            json.dumps([p.to_dict() for p in stored.properties], ensure_ascii=False),
            json.dumps([link.to_dict() for link in stored.links], ensure_ascii=False),
            stored.fetched_at,
            stored.updated_at,
            stored.confidence,
            1 if stored.degraded else 0,
        ),
    )
    conn.commit()
    return True


def lookup_db(conn: sqlite3.Connection, barcode_normalized: str) -> Product | None:
    """Fetch one product from SQLite by normalized barcode; None on miss."""
    row = conn.execute(
        """
        SELECT barcode, barcode_normalized, name, brand, description,
               image_url, image_local_path, source, source_url,
               gtin14, gtin_format, digital_link_uri, resolver_domain,
               batch_lot, serial_number, expiry_date,
               category, sku, mpn, properties_json, links_json,
               fetched_at, updated_at, confidence, degraded
        FROM products WHERE barcode_normalized = ?
        """,
        (barcode_normalized,),
    ).fetchone()
    if row is None:
        return None
    return _product_from_row(row)


def _product_from_row(row: tuple[Any, ...]) -> Product:
    """Rebuild a Product from a SELECT row (column order is the query's)."""
    return Product(
        barcode=row[0],
        barcode_normalized=row[1],
        name=row[2],
        brand=row[3],
        description=row[4],
        image_url=row[5],
        image_local_path=row[6],
        source=row[7],
        source_url=row[8],
        gtin14=row[9],
        gtin_format=row[10],
        digital_link_uri=row[11],
        resolver_domain=row[12],
        batch_lot=row[13],
        serial_number=row[14],
        expiry_date=row[15],
        category=row[16],
        sku=row[17],
        mpn=row[18],
        properties=json.loads(row[19] or "[]"),
        links=json.loads(row[20] or "[]"),
        fetched_at=row[21],
        updated_at=row[22],
        confidence=row[23],
        degraded=bool(row[24]),
    )


def list_products(
    conn: sqlite3.Connection, *, limit: int = 25, offset: int = 0, query: str = ""
) -> list[Product]:
    """Products newest-first, optionally filtered by name/barcode text."""
    if query:
        like = f"%{query}%"
        rows = conn.execute(
            """
            SELECT barcode, barcode_normalized, name, brand, description,
                   image_url, image_local_path, source, source_url,
                   gtin14, gtin_format, digital_link_uri, resolver_domain,
                   batch_lot, serial_number, expiry_date,
                   category, sku, mpn, properties_json, links_json,
                   fetched_at, updated_at, confidence, degraded
            FROM products
            WHERE name LIKE ? OR barcode LIKE ? OR barcode_normalized LIKE ?
            ORDER BY fetched_at DESC LIMIT ? OFFSET ?
            """,
            (like, like, like, limit, offset),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT barcode, barcode_normalized, name, brand, description,
                   image_url, image_local_path, source, source_url,
                   gtin14, gtin_format, digital_link_uri, resolver_domain,
                   batch_lot, serial_number, expiry_date,
                   category, sku, mpn, properties_json, links_json,
                   fetched_at, updated_at, confidence, degraded
            FROM products ORDER BY fetched_at DESC LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
    return [_product_from_row(row) for row in rows]


def count_products(conn: sqlite3.Connection, *, query: str = "") -> int:
    """Row count for the products list (same filter as list_products)."""
    if query:
        like = f"%{query}%"
        row = conn.execute(
            "SELECT COUNT(*) FROM products WHERE name LIKE ? OR barcode LIKE ?"
            " OR barcode_normalized LIKE ?",
            (like, like, like),
        ).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) FROM products").fetchone()
    return int(row[0]) if row else 0


def delete_product(conn: sqlite3.Connection, barcode_normalized: str) -> bool:
    """Delete one product by normalized barcode; True when a row was removed."""
    cursor = conn.execute(
        "DELETE FROM products WHERE barcode_normalized = ?", (barcode_normalized,)
    )
    conn.commit()
    return cursor.rowcount > 0


def append_jsonl(jsonl_path: Path, product: Product) -> None:
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(product.to_dict(), ensure_ascii=False) + "\n")


def download_image(product: Product, images_dir: Path, timeout: float = 15.0) -> Product:
    """Download the product image once, named by barcode + URL hash.

    Skips when there is no image URL or the file already exists.
    Returns a new Product with ``image_local_path`` set (or the
    original product unchanged when nothing was downloaded).
    """
    if not product.image_url:
        return product
    images_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(product.image_url.encode("utf-8")).hexdigest()[:12]
    suffix = Path(product.image_url.split("?")[0]).suffix or ".jpg"
    if len(suffix) > 5 or "/" in suffix:
        suffix = ".jpg"
    filename = f"{product.barcode_normalized}-{digest}{suffix}"
    target = images_dir / filename
    if target.exists():
        return Product(**{**product.to_dict(), "image_local_path": str(target)})
    # image_url is validated http(s) by Product.__post_init__
    # (clean_url rejects anything else), so this urlopen is safe.
    request = urllib.request.Request(  # noqa: S310
        product.image_url,
        headers={"User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            content_type = response.headers.get_content_type()
            if not content_type.startswith("image/"):
                return product
            data = response.read(5_000_000)
    except (urllib.error.URLError, OSError, ValueError):
        # A failed image download is not a failed lookup: keep the
        # product, just without a local image. (Narrow on purpose —
        # a programming error here should still surface.)
        return product
    target.write_bytes(data)
    return Product(**{**product.to_dict(), "image_local_path": str(target)})
