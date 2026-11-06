"""The lookup pipeline: first hit wins, in source priority order.

Order: ingested SQLite first (so a dump file you already ingested
— and then deleted — still answers), then live dump files, then the
OpenFoodFacts API, then explicit web URLs (generic web). Go-UPC is
not in this pipeline: its adapter is a bulk-export reader, used
through ``ingest`` only.

A source returns None on a miss. A throttled fetch raises
``Throttled`` (generic_web) or returns a degraded flag (OFF) —
either way the pipeline records ``degraded=True`` on the run and
does *not* count the code as a miss in a measurement.

Dump files are indexed once per (path, size, mtime) signature and
cached: ``measure`` / ``backfill`` call ``lookup`` once per code,
and re-reading a multi-GB dump for every code would make a 100-code
sample take 100 dump reads. The cache key includes size + mtime, so
replacing a dump file rebuilds the index instead of serving stale
rows. The trade-off is memory — the index holds one Product per
code — which is why the documented workflow for big dumps is
``ingest`` first (SQLite) and ``--dump`` only for small files.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import lru_cache
from pathlib import Path

from product_lookup.schema import Product, normalize_barcode
from product_lookup.sources import generic_web, local_dump, openfoodfacts
from product_lookup.store import lookup_db, open_db

LookupFn = Callable[[str], Product | None]


def _dump_signature(dump_files: list[Path]) -> tuple[tuple[str, int, int], ...]:
    """Cache key for a dump set: path + size + mtime per file.

    A replaced dump has a new size or mtime, so the cached index is
    never served for a file that changed underneath it.
    """
    signature: list[tuple[str, int, int]] = []
    for dump in dump_files:
        stat = dump.stat()
        signature.append((str(dump), stat.st_size, stat.st_mtime_ns))
    return tuple(signature)


@lru_cache(maxsize=8)
def _dump_index(signature: tuple[tuple[str, int, int], ...]) -> dict[str, Product]:
    """Build the first-file-wins index for one dump signature, once."""
    index: dict[str, Product] = {}
    for path, _, _ in signature:
        for product in local_dump.iter_dump_products(Path(path)):
            key = product.barcode_normalized
            if key and key not in index and product.name:
                index[key] = product
    return index


def clear_dump_index_cache() -> None:
    """Drop the cached dump indexes (tests, or a dump edited in place)."""
    _dump_index.cache_clear()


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
        conn = open_db(db_path)
        try:
            found = lookup_db(conn, normalize_barcode(code))
        finally:
            conn.close()
        if found is not None:
            return found, False
    if dump_files:
        found = _dump_index(_dump_signature(dump_files)).get(normalize_barcode(code))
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
            except generic_web.Throttled:
                degraded = True
                continue
            if found is not None:
                return Product(**{**found.to_dict(), "degraded": degraded}), degraded
    return None, degraded
