"""Seed data for the frozen site.

``freeze`` never renders the live database: a real products.db can
hold hundreds of thousands of rows, and freezing it would write one
HTML file per product plus a multi-megabyte search snapshot. Instead
the freeze builds a scratch database from this small, hand-checked
seed file (``sample/seed_products.json``) — three real products whose
names were verified against the Open Food Facts API, plus one
clearly-labelled mock. Edit the JSON to change what the public demo
shows; the live app never reads it.
"""

from __future__ import annotations

import json
from pathlib import Path

from product_lookup.schema import Product
from product_lookup.store import open_db, upsert

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_SEED_FILE = REPO_ROOT / "sample" / "seed_products.json"


def load_seed_products(seed_file: Path | None = None) -> list[Product]:
    """Load the seed file into Products; raises on a bad file."""
    path = seed_file or DEFAULT_SEED_FILE
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"seed file must hold a JSON list: {path}")
    products: list[Product] = []
    for row in raw:
        if not isinstance(row, dict) or not row.get("barcode") or not row.get("name"):
            raise ValueError(f"seed row needs a barcode and a name: {row!r}")
        products.append(
            Product.from_raw(str(row["barcode"]), row, source=str(row.get("source", "seed")))
        )
    return products


def seed_db(db_path: Path, seed_file: Path | None = None) -> list[Product]:
    """Create a fresh SQLite DB from the seed file and return the rows."""
    products = load_seed_products(seed_file)
    conn = open_db(db_path)
    try:
        for product in products:
            upsert(conn, product)
    finally:
        conn.close()
    return products


def build_seed_data_dir(data_dir: Path, seed_file: Path | None = None) -> list[Product]:
    """Build a scratch data dir (products.db + manifest.jsonl) from seed.

    The manifest gets one line for the seed file itself, so the frozen
    manifest page shows where the demo data came from.
    """
    from product_lookup.manifest import IngestedSource, append_manifest

    data_dir.mkdir(parents=True, exist_ok=True)
    products = seed_db(data_dir / "products.db", seed_file)
    seed_path = seed_file or DEFAULT_SEED_FILE
    append_manifest(
        data_dir / "manifest.jsonl",
        IngestedSource(
            kind="seed",
            filename=seed_path.name,
            path=str(seed_path),
            url="",
            size_bytes=seed_path.stat().st_size,
            sha256="",
            rows_seen=len(products),
            rows_kept=len(products),
            status="present",
        ),
    )
    return products
