from __future__ import annotations

from pathlib import Path

from product_lookup.pipeline import lookup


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
