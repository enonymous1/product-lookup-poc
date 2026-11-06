from __future__ import annotations

import pytest

from product_lookup.schema import Product, normalize_barcode


def test_normalize_barcode_strips_leading_zeros_and_junk() -> None:
    assert normalize_barcode("012345678905") == "12345678905"
    assert normalize_barcode(" 049000050103 ") == "49000050103"
    assert normalize_barcode("abc") == ""
    assert normalize_barcode("000") == "0"


def test_product_rejects_bad_confidence_and_urls() -> None:
    with pytest.raises(ValueError):
        Product(barcode="123", barcode_normalized="123", name="x", confidence=1.5)
    with pytest.raises(ValueError):
        Product(barcode="123", barcode_normalized="123", name="x", image_url="ftp://x/y.jpg")
    with pytest.raises(ValueError):
        Product(barcode="abc", barcode_normalized="", name="x")


def test_from_raw_filters_nulls_and_blanks() -> None:
    product = Product.from_raw(
        "049000050103",
        {"name": None, "brands": "  Coca-Cola  ", "image_url": None, "url": "not-a-url"},
        source="openfoodfacts",
    )
    # name is empty (null filtered) but the record shape is still valid;
    # callers reject nameless records, from_raw only guarantees shape.
    assert product.name == ""
    assert product.brand == "Coca-Cola"
    assert product.image_url == ""
    assert product.source_url == ""
    assert product.barcode_normalized == "49000050103"


def test_from_raw_rejects_nameless_barcode_shape() -> None:
    # A barcode with no digits at all cannot become a Product.
    with pytest.raises(ValueError):
        Product.from_raw("abc", {"name": "x"}, source="test")
