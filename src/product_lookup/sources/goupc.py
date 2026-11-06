"""Go-UPC adapter — STUB, intentionally not wired to the live API yet.

Measured 2026-11-05/06 for the 208-scan backfill: the API plan is
$74.95/mo for 5,000 lookups (too much for a one-off backfill); the
interesting part is bulk lookup — paste a barcode list, preview free,
pay $0.19 per item only for the ones it actually finds.

So this adapter covers the *bulk* path, not the API: it reads a
Go-UPC bulk-export CSV (barcode, name, brand, description,
image_url) that you download by hand from their bulk tool, and
normalizes each row to the one schema. No key is stored, no key is
sent, nothing is fetched live. If you later want the live API, add a
separate adapter that reads ``GOUPC_API_KEY`` from the environment
and never logs it — do not retrofit a key into this file.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from product_lookup.schema import Product, normalize_barcode


def iter_bulk_rows(export_csv: Path) -> Any:
    """Yield Product records from a hand-downloaded Go-UPC bulk export."""
    with export_csv.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            barcode = (row.get("barcode") or row.get("upc") or "").strip()
            name = (row.get("name") or row.get("title") or "").strip()
            if not barcode or not name:
                continue
            yield Product(
                barcode=barcode,
                barcode_normalized=normalize_barcode(barcode),
                name=name,
                brand=(row.get("brand") or "").strip(),
                description=(row.get("description") or "").strip(),
                image_url=(row.get("image_url") or row.get("image") or "").strip(),
                source="goupc_bulk",
                confidence=1.0,
            )
