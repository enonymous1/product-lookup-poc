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
import urllib.request
from pathlib import Path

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
    fetched_at TEXT NOT NULL,
    confidence REAL NOT NULL,
    degraded INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    found INTEGER NOT NULL DEFAULT 0,
    degraded INTEGER NOT NULL DEFAULT 0
);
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


def open_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA_SQL)
    return conn


def upsert(conn: sqlite3.Connection, product: Product) -> bool:
    """Insert, or replace only when the new record names a source.

    First source wins across a single pipeline run is enforced by
    the pipeline (it stops at the first hit); this upsert is the
    second guard for re-runs: a nameless record never overwrites
    a named one.
    """
    if not product.name:
        return False
    conn.execute(
        """
        INSERT INTO products
            (barcode_normalized, barcode, name, brand, description,
             image_url, image_local_path, source, source_url,
             fetched_at, confidence, degraded)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(barcode_normalized) DO UPDATE SET
            barcode=excluded.barcode, name=excluded.name,
            brand=excluded.brand, description=excluded.description,
            image_url=excluded.image_url,
            image_local_path=excluded.image_local_path,
            source=excluded.source, source_url=excluded.source_url,
            fetched_at=excluded.fetched_at,
            confidence=excluded.confidence, degraded=excluded.degraded
        """,
        (
            product.barcode_normalized,
            product.barcode,
            product.name,
            product.brand,
            product.description,
            product.image_url,
            product.image_local_path,
            product.source,
            product.source_url,
            product.fetched_at,
            product.confidence,
            1 if product.degraded else 0,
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
               fetched_at, confidence, degraded
        FROM products WHERE barcode_normalized = ?
        """,
        (barcode_normalized,),
    ).fetchone()
    if row is None:
        return None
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
        fetched_at=row[9],
        confidence=row[10],
        degraded=bool(row[11]),
    )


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
    request = urllib.request.Request(
        product.image_url,
        headers={"User-Agent": "product-lookup-poc/0.1.0 (private proof of concept)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get_content_type()
            if not content_type.startswith("image/"):
                return product
            data = response.read(5_000_000)
    except Exception:
        return product
    target.write_bytes(data)
    return Product(**{**product.to_dict(), "image_local_path": str(target)})
