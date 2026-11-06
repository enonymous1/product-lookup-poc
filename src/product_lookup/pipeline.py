"""The lookup pipeline: first hit wins, in source priority order.

Order: local dumps (OFF/OPF, then USDA) → OpenFoodFacts API →
generic web (only when the caller supplies explicit URLs) →
Go-UPC bulk (only when a hand-downloaded export is supplied).

A source returns None on a miss. A throttled fetch raises
``_Throttled`` (generic_web) or returns a degraded flag (OFF) —
either way the pipeline records ``degraded=True`` on the run and
does *not* count the code as a miss in a measurement.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

from product_lookup.schema import Product, normalize_barcode
from product_lookup.sources import generic_web, local_dump, openfoodfacts

LookupFn = Callable[[str], Product | None]


def _dump_lookup(dump_files: list[Path]) -> LookupFn:
    """Build a lookup over local dumps, first file wins per code."""
    index: dict[str, Product] = {}
    for dump in dump_files:
        fmt = local_dump.detect_format(dump)
        source = "usda" if fmt.startswith("usda") else "opf_dump"
        for code, name, brand in local_dump.iter_dump_rows(dump):
            key = normalize_barcode(code)
            if key and key not in index and name:
                index[key] = Product(
                    barcode=code,
                    barcode_normalized=key,
                    name=name,
                    brand=brand,
                    source=source,
                    source_url=str(dump),
                    confidence=1.0,
                )
    return lambda code: index.get(normalize_barcode(code))


def lookup(
    code: str,
    *,
    dump_files: list[Path] | None = None,
    use_openfoodfacts: bool = True,
    web_urls: Iterable[str] | None = None,
    db_path: Path | None = None,
) -> tuple[Product | None, bool]:
    """Look one barcode up. Returns (product_or_None, degraded).

    ``degraded`` is True when any live source was throttled during
    this lookup, even if another source answered.

    Order: ingested SQLite first (so a dump file you already
    ingested — and then deleted — still answers), then live dump
    files, then the OpenFoodFacts API, then explicit web URLs.
    """
    degraded = False
    if db_path is not None and db_path.exists():
        from product_lookup.store import lookup_db, open_db

        conn = open_db(db_path)
        try:
            found = lookup_db(conn, normalize_barcode(code))
        finally:
            conn.close()
        if found is not None:
            return found, False
    if dump_files:
        found = _dump_lookup(dump_files)(code)
        if found is not None:
            return found, False
    if use_openfoodfacts:
        try:
            found = openfoodfacts.lookup(code)
        except Exception:
            found = None
        if found is not None:
            return found, found.degraded
    if web_urls:
        for url in web_urls:
            try:
                found = generic_web.lookup_url(code, url)
            except generic_web._Throttled:
                degraded = True
                continue
            if found is not None:
                return Product(**{**found.to_dict(), "degraded": degraded}), degraded
    return None, degraded
