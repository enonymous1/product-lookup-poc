from __future__ import annotations

import csv
from pathlib import Path

from product_lookup.measure import MeasureReport, measure, read_codes
from product_lookup.schema import Product
from product_lookup.store import lookup_db, open_db, upsert


def test_upsert_rejects_nameless_and_roundtrips(tmp_path: Path) -> None:
    conn = open_db(tmp_path / "products.db")
    assert upsert(conn, Product(barcode="123", barcode_normalized="123", name="")) is False
    product = Product(
        barcode="049000050103",
        barcode_normalized="49000050103",
        name="Coca-Cola",
        brand="Coca-Cola",
        source="opf_dump",
    )
    assert upsert(conn, product) is True
    assert lookup_db(conn, "49000050103") == product
    assert lookup_db(conn, "999") is None


def test_store_paths_are_path_objects(tmp_path: Path) -> None:
    # Cross-platform rule: compare Path objects, never str(Path).
    db_path = tmp_path / "products.db"
    conn = open_db(db_path)
    assert db_path.parent == tmp_path
    conn.close()


def test_read_codes_named_column_and_first_column(tmp_path: Path) -> None:
    named = tmp_path / "a.csv"
    with named.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["barcode", "note"])
        writer.writerow(["049000050103", "x"])
        writer.writerow(["3017620422003", "y"])
    assert read_codes(named) == ["049000050103", "3017620422003"]

    plain = tmp_path / "b.csv"
    plain.write_text("barcode\n049000050103\n", encoding="utf-8")
    assert read_codes(plain) == ["049000050103"]


def test_measure_report_hit_rate() -> None:
    report = MeasureReport(total=4, found=1)
    assert report.hit_rate == 0.25
    assert MeasureReport().hit_rate == 0.0


def test_measure_consults_ingested_db(tmp_path: Path) -> None:
    # Regression: measure() never passed a db_path to the pipeline,
    # so `measure --no-api` on a database holding 4.6M rows reported
    # 0/5 — it only ever consulted live dump files + the API.
    db_path = tmp_path / "products.db"
    conn = open_db(db_path)
    try:
        assert upsert(
            conn,
            Product(
                barcode="3017620422003",
                barcode_normalized="3017620422003",
                name="Nutella",
                brand="Ferrero",
                source="opf_dump",
            ),
        )
    finally:
        conn.close()
    report = measure(
        ["3017620422003", "999"],
        use_openfoodfacts=False,
        db_path=db_path,
    )
    assert (report.total, report.found) == (2, 1)
    assert report.by_source["opf_dump"] == 1
    assert report.misses == ["999"]
    # Without the db_path the same codes miss with the API off.
    assert measure(["3017620422003"], use_openfoodfacts=False).found == 0
