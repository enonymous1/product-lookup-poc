from __future__ import annotations

import csv
import zipfile
from pathlib import Path

import pytest

from product_lookup.sources.local_dump import (
    DumpError,
    detect_format,
    iter_dump_rows,
    iter_usda_zip_rows,
)


def _write_off_csv(path: Path) -> None:
    # Tab-separated OFF-style dump, with a null/blank name row that
    # must be filtered out (nullable-field rule).
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["code", "product_name", "brands"])
        writer.writerow(["049000050103", "Coca-Cola", "Coca-Cola"])
        writer.writerow(["012345678905", "", "No Name Brand"])
        writer.writerow(["3017620422003", "Nutella", "Ferrero"])


def test_off_dump_filters_nameless_rows(tmp_path: Path) -> None:
    dump = tmp_path / "products.csv"
    _write_off_csv(dump)
    assert detect_format(dump) == "off"
    rows = list(iter_dump_rows(dump))
    assert rows == [
        ("049000050103", "Coca-Cola", "Coca-Cola"),
        ("3017620422003", "Nutella", "Ferrero"),
    ]


def test_off_dump_only_codes_filter(tmp_path: Path) -> None:
    dump = tmp_path / "products.csv"
    _write_off_csv(dump)
    rows = list(iter_dump_rows(dump, only_codes={"3017620422003"}))
    assert rows == [("3017620422003", "Nutella", "Ferrero")]


def test_unknown_format_raises(tmp_path: Path) -> None:
    dump = tmp_path / "weird.csv"
    dump.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(DumpError):
        detect_format(dump)


def test_usda_zip_joins_food_descriptions(tmp_path: Path) -> None:
    zpath = tmp_path / "usda.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr(
            "branded_food.csv",
            "fdc_id,gtin_upc,brand_name,brand_owner,short_description\n"
            "1,012345678905,Acme,,Acme short\n",
        )
        zf.writestr("food.csv", "fdc_id,description\n1,Acme full description\n")
    assert detect_format(zpath) == "usda_zip"
    rows = list(iter_usda_zip_rows(zpath))
    assert rows == [("012345678905", "Acme full description", "Acme")]
