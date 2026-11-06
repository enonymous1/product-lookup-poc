from __future__ import annotations

import csv
from pathlib import Path

import product_lookup.sources.local_dump as local_dump
from product_lookup.pipeline import clear_dump_index_cache, lookup


def _write_off_csv(path: Path, rows: list[tuple[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["code", "product_name", "brands"])
        for code, name in rows:
            writer.writerow([code, name, "Test Brand"])


def test_lookup_miss_without_api(tmp_path: Path) -> None:
    product, degraded = lookup("049000050103", use_openfoodfacts=False)
    assert product is None
    assert degraded is False


def test_lookup_db_first(tmp_path: Path) -> None:
    from product_lookup.schema import Product
    from product_lookup.store import open_db, upsert

    db = tmp_path / "products.db"
    conn = open_db(db)
    upsert(
        conn,
        Product(
            barcode="049000050103",
            barcode_normalized="49000050103",
            name="Coca-Cola",
            source="opf_dump",
        ),
    )
    conn.close()
    # No API, no dumps — the ingested DB alone answers.
    product, _ = lookup("049000050103", use_openfoodfacts=False, db_path=db)
    assert product is not None
    assert product.name == "Coca-Cola"
    assert product.source == "opf_dump"


def test_dump_index_is_built_once_per_file(tmp_path: Path, monkeypatch) -> None:
    # The old pipeline rebuilt the whole dump index on every lookup —
    # a 100-code measure over a dump re-read it 100 times. The index
    # is now cached per (path, size, mtime); count the builds.
    dump = tmp_path / "products.csv"
    _write_off_csv(dump, [("049000050103", "Coca-Cola")])
    clear_dump_index_cache()
    calls = 0
    real_iter = local_dump.iter_dump_products

    def counting(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal calls
        calls += 1
        yield from real_iter(*args, **kwargs)

    monkeypatch.setattr(local_dump, "iter_dump_products", counting)
    product, _ = lookup("049000050103", dump_files=[dump], use_openfoodfacts=False)
    assert product is not None and product.name == "Coca-Cola"
    assert lookup("049000050103", dump_files=[dump], use_openfoodfacts=False)[0] is not None
    assert lookup("0000000000000", dump_files=[dump], use_openfoodfacts=False)[0] is None
    assert calls == 1


def test_dump_index_rebuilds_when_the_file_changes(tmp_path: Path) -> None:
    dump = tmp_path / "products.csv"
    _write_off_csv(dump, [("049000050103", "Coca-Cola")])
    clear_dump_index_cache()
    assert lookup("049000050103", dump_files=[dump], use_openfoodfacts=False)[0] is not None
    # A longer file has a new size, so the signature changes and the
    # cached index is rebuilt instead of serving stale rows.
    _write_off_csv(dump, [("049000050103", "Coca-Cola"), ("3017620422003", "Nutella")])
    product, _ = lookup("3017620422003", dump_files=[dump], use_openfoodfacts=False)
    assert product is not None and product.name == "Nutella"
