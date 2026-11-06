from __future__ import annotations

import csv
from pathlib import Path

from product_lookup.sources.goupc import iter_bulk_rows


def _write_bulk(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["barcode", "name", "brand", "image_url"])
        writer.writerow(["049000050103", "Coca-Cola", "Coca-Cola", "https://example.com/cola.jpg"])
        # A non-http image URL must not kill the import: the row is
        # kept with the image dropped, not raised out of the loop.
        writer.writerow(["3017620422003", "Nutella", "Ferrero", "ftp://example.com/nutella.jpg"])
        # A barcode with no digits cannot become a Product: skipped.
        writer.writerow(["abc", "No Digits", "Nobody", ""])
        # A nameless row is skipped, as in every other adapter.
        writer.writerow(["012345678905", "", "No Name", ""])


def test_bulk_rows_skip_bad_rows_instead_of_crashing(tmp_path: Path) -> None:
    export = tmp_path / "goupc.csv"
    _write_bulk(export)
    products = list(iter_bulk_rows(export))
    assert [(p.barcode, p.name) for p in products] == [
        ("049000050103", "Coca-Cola"),
        ("3017620422003", "Nutella"),
    ]
    assert products[0].image_url == "https://example.com/cola.jpg"
    assert products[1].image_url == ""
    assert all(p.source == "goupc_bulk" for p in products)
