from __future__ import annotations

import gzip
import json
from pathlib import Path

from product_lookup.manifest import ingest_dump
from product_lookup.pipeline import lookup
from product_lookup.sources.local_dump import detect_format, iter_dump_products
from product_lookup.sources.off_jsonl import (
    OFF_JSONL_URL,
    is_off_jsonl,
    iter_off_jsonl_products,
    product_from_off_json,
)

# Shape of a real line from openfoodfacts-products.jsonl.gz, trimmed
# to the fields this POC maps (Nutella 3017620422003, plus a minimal
# second product, a nameless row, and a malformed line).
NUTELLA = {
    "code": "3017620422003",
    "product_name": "Nutella",
    "brands": "Ferrero",
    "generic_name": "Pâte à tartiner aux noisettes et au cacao",
    "image_front_url": "https://images.openfoodfacts.org/images/products/301/762/042/2003/front_en.879.400.jpg",
    "url": "https://world.openfoodfacts.org/product/3017620422003/nutella-ferrero",
    "categories": "en:Spreads, en:Sweet-spreads, en:Chocolate-spreads",
    "nutriscore_grade": "e",
    "quantity": "750 g",
}
MINIMAL = {"code": "049000050103", "product_name": "Coca-Cola", "brands": "Coca-Cola"}
NAMELESS = {"code": "012345678905", "product_name": "", "brands": "No Name Brand"}


def _write_jsonl(path: Path, lines: list[object]) -> None:
    text = "\n".join(line if isinstance(line, str) else json.dumps(line) for line in lines)
    if path.suffix == ".gz":
        with gzip.open(path, "wt", encoding="utf-8", newline="\n") as handle:
            handle.write(text + "\n")
    else:
        path.write_text(text + "\n", encoding="utf-8")


def test_jsonl_url_is_the_published_export() -> None:
    assert OFF_JSONL_URL == "https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz"


def test_product_mapping_drops_placeholder_strings(tmp_path: Path) -> None:
    # Live shape from the first lines of the real dump: categories is
    # the literal string "null" and nutriscore_grade is "unknown".
    # Neither is data — both must be dropped, not stored.
    raw = {
        "code": "0000101209159",
        "product_name": "Véritable pâte à tartiner noisettes chocolat noir",
        "brands": "Bovetti",
        "categories": "null",
        "nutriscore_grade": "unknown",
        "quantity": "350 g",
    }
    product = product_from_off_json(raw)
    assert product is not None
    assert product.gtin14 == "00000101209159"
    assert product.gtin_format == "EAN-13"
    assert product.category == ""
    assert [(p.name, p.value) for p in product.properties] == [("Quantity", "350 g")]


def test_product_mapping_uses_dynamic_layer(tmp_path: Path) -> None:
    product = product_from_off_json(NUTELLA)
    assert product is not None
    assert product.name == "Nutella"
    assert product.brand == "Ferrero"
    assert product.gtin14 == "03017620422003"
    assert product.category == "Spreads"
    assert product.image_url.startswith("https://images.openfoodfacts.org/")
    assert product.source_url == NUTELLA["url"]
    assert product.source == "opf_dump"
    assert product.confidence == 1.0
    assert [(p.name, p.value) for p in product.properties] == [
        ("Nutri-Score", "E"),
        ("Quantity", "750 g"),
    ]
    assert product.to_jsonld()["additionalProperty"][0] == {
        "@type": "PropertyValue",
        "name": "Nutri-Score",
        "value": "E",
    }


def test_product_mapping_rejects_nameless_and_codeless() -> None:
    assert product_from_off_json(NAMELESS) is None
    assert product_from_off_json({"product_name": "No Code"}) is None
    assert product_from_off_json(MINIMAL) is not None


def test_detect_and_iterate_gz_and_plain(tmp_path: Path) -> None:
    lines: list[object] = [NUTELLA, MINIMAL, NAMELESS, "{not json", ""]
    gz = tmp_path / "products.jsonl.gz"
    plain = tmp_path / "products.jsonl"
    _write_jsonl(gz, lines)
    _write_jsonl(plain, lines)
    for dump in (gz, plain):
        assert detect_format(dump) == "off_jsonl"
        assert is_off_jsonl(dump) is True
        products = list(iter_off_jsonl_products(dump))
        assert [p.barcode for p in products] == ["3017620422003", "049000050103"]
        # Malformed line + nameless row are skipped, never fatal.
        assert all(p.name for p in products)


def test_iter_dump_products_unifies_jsonl_and_csv(tmp_path: Path) -> None:
    dump = tmp_path / "products.jsonl.gz"
    _write_jsonl(dump, [NUTELLA, MINIMAL])
    products = list(iter_dump_products(dump))
    assert len(products) == 2
    assert products[0].properties[0].name == "Nutri-Score"


def test_only_codes_filter_matches_stripped_variants(tmp_path: Path) -> None:
    dump = tmp_path / "products.jsonl"
    _write_jsonl(dump, [NUTELLA, MINIMAL])
    products = list(iter_off_jsonl_products(dump, only_codes={"3017620422003"}))
    assert [p.barcode for p in products] == ["3017620422003"]
    # The 13-digit form also matches a 12-digit wanted code.
    products = list(iter_off_jsonl_products(dump, only_codes={"49000050103"}))
    assert [p.barcode for p in products] == ["049000050103"]


def test_pipeline_lookup_answers_from_jsonl_dump(tmp_path: Path) -> None:
    dump = tmp_path / "products.jsonl.gz"
    _write_jsonl(dump, [NUTELLA])
    product, degraded = lookup("3017620422003", dump_files=[dump], use_openfoodfacts=False)
    assert product is not None
    assert product.name == "Nutella"
    assert product.category == "Spreads"
    assert degraded is False
    assert lookup("0000000000000", dump_files=[dump], use_openfoodfacts=False)[0] is None


def test_ingest_records_off_jsonl_kind_and_is_idempotent(tmp_path: Path) -> None:
    dump = tmp_path / "products.jsonl.gz"
    _write_jsonl(dump, [NUTELLA, MINIMAL, NAMELESS])
    data_dir = tmp_path / "data"
    entry, was_new = ingest_dump(dump, data_dir=data_dir, url=OFF_JSONL_URL)
    assert was_new is True
    assert entry.kind == "off_jsonl"
    assert entry.url == OFF_JSONL_URL
    assert entry.rows_seen == 2  # nameless row never yields
    assert entry.rows_kept == 2
    # Re-ingest of the same file is a no-op (checksum), not a duplicate.
    entry2, was_new2 = ingest_dump(dump, data_dir=data_dir, url=OFF_JSONL_URL)
    assert was_new2 is False
    assert entry2.sha256 == entry.sha256
    from product_lookup.store import lookup_db, open_db

    conn = open_db(data_dir / "products.db")
    back = lookup_db(conn, "3017620422003")
    assert back is not None
    assert back.category == "Spreads"
    assert back.properties[0].name == "Nutri-Score"
    assert back.source_url == NUTELLA["url"]
