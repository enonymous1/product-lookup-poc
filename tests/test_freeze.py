from __future__ import annotations

import json
from pathlib import Path

from product_lookup.schema import Product
from product_lookup.store import open_db, upsert
from product_lookup.web import freeze as freeze_mod
from product_lookup.web.freeze import _rewrite_links, freeze_app, freeze_seed
from product_lookup.web.seed import load_seed_products

SEED_NAMES = {"Nutella", "Coca-Cola", "Twix glacé", "Sample Biscuits (demo data)"}


def test_seed_file_loads_and_is_small_and_checked(tmp_path: Path) -> None:
    products = load_seed_products()
    assert {p.name for p in products} == SEED_NAMES
    assert len(products) == 4
    # Every seed barcode is a real GTIN (the mock uses GS1's example code).
    assert all(p.gtin14 for p in products)
    assert all(p.source for p in products)


def test_freeze_seed_renders_static_site(tmp_path: Path) -> None:
    out = tmp_path / "site"
    result = freeze_seed(out)
    assert result["products"] == 4
    for name in (
        "index.html",
        "products.html",
        "manifest.html",
        "ingest.html",
        "products.json",
        "style.css",
        "search.js",
    ):
        assert (out / name).is_file(), name
    product_pages = sorted(out.glob("product-*.html"))
    assert len(product_pages) == 4

    index = (out / "index.html").read_text(encoding="utf-8")
    # Frozen banner + sample data visible; no live form actions.
    assert "Static preview" in index
    assert "Nutella" in index
    assert 'action="/' not in index
    assert "search.js" in index
    nutella = (out / "product-3017620422003.html").read_text(encoding="utf-8")
    assert "Nutella" in nutella and "Ferrero" in nutella
    assert 'action="#"' in nutella  # edit/delete forms are inert
    manifest = (out / "manifest.html").read_text(encoding="utf-8")
    assert "seed_products.json" in manifest

    snapshot = json.loads((out / "products.json").read_text(encoding="utf-8"))
    assert {row["name"] for row in snapshot} == SEED_NAMES
    assert snapshot[0].keys() == {
        "barcode",
        "barcode_normalized",
        "name",
        "brand",
        "gtin14",
        "category",
    }


def test_rewrite_links_handles_single_quotes() -> None:
    html = "<a href='/product/3017620422003'>x</a><form action='/ingest'>"
    out = _rewrite_links(html, {"/product/3017620422003": "product-3017620422003.html"})
    assert "href='product-3017620422003.html'" in out
    assert "action='#'" in out


def test_freeze_pages_past_the_old_1000_cap(tmp_path: Path, monkeypatch) -> None:
    # v0.5.1: freeze_app pages through the whole table instead of
    # silently dropping rows past 1000. Shrink the page size to 2 so
    # 5 products prove the paging loop without 1000 renders.
    monkeypatch.setattr(freeze_mod, "FREEZE_PAGE_SIZE", 2)
    data_dir = tmp_path / "data"
    conn = open_db(data_dir / "products.db")
    # (barcode, normalized): Coca-Cola's normalized form drops the
    # leading zero, as normalize_barcode does — storing the raw code
    # as the key would make the detail page 404.
    for i, (code, normalized) in enumerate(
        [
            ("3017620422003", "3017620422003"),
            ("049000050103", "49000050103"),
            ("5000159484695", "5000159484695"),
            ("5901234123457", "5901234123457"),
            ("4006381333931", "4006381333931"),
        ]
    ):
        upsert(
            conn,
            Product(
                barcode=code,
                barcode_normalized=normalized,
                name=f"Product {i}",
                brand="Test",
                source="seed",
            ),
        )
    conn.close()
    result = freeze_app(data_dir, tmp_path / "site", seed_count=5)
    assert result["products"] == 5
    assert len(list((tmp_path / "site").glob("product-*.html"))) == 5


def test_freeze_never_touches_the_real_data_dir(tmp_path: Path) -> None:
    # The freeze builds its own scratch data dir; a real products.db
    # sitting next to it must be byte-identical afterwards.
    real_data = tmp_path / "data"
    real_data.mkdir()
    marker = real_data / "products.db"
    marker.write_bytes(b"untouched")
    out = tmp_path / "site"
    freeze_seed(out)
    assert marker.read_bytes() == b"untouched"
    assert not (real_data / "manifest.jsonl").exists()
