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
    gtin14 TEXT NOT NULL DEFAULT '',
    gtin_format TEXT NOT NULL DEFAULT '',
    digital_link_uri TEXT NOT NULL DEFAULT '',
    resolver_domain TEXT NOT NULL DEFAULT '',
    batch_lot TEXT NOT NULL DEFAULT '',
    serial_number TEXT NOT NULL DEFAULT '',
    expiry_date TEXT NOT NULL DEFAULT '',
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
             gtin14, gtin_format, digital_link_uri, resolver_domain,
             batch_lot, serial_number, expiry_date,
             fetched_at, confidence, degraded)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            product.gtin14,
            product.gtin_format,
            product.digital_link_uri,
            product.resolver_domain,
            product.batch_lot,
            product.serial_number,
            product.expiry_date,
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
               gtin14, gtin_format, digital_link_uri, resolver_domain,
               batch_lot, serial_number, expiry_date,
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
        gtin14=row[9],
        gtin_format=row[10],
        digital_link_uri=row[11],
        resolver_domain=row[12],
        batch_lot=row[13],
        serial_number=row[14],
        expiry_date=row[15],
        fetched_at=row[16],
        confidence=row[17],
        degraded=bool(row[18]),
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
