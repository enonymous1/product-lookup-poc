from __future__ import annotations

import json
from pathlib import Path

import pytest

from product_lookup import gs1
from product_lookup.schema import Product


def _conformance() -> dict:
    """Shared GS1 fixture — the same file web/src/gs1.test.ts reads."""
    return json.loads((Path(__file__).parent / "fixtures" / "gs1_conformance.json").read_text())


def test_conformance_fixture() -> None:
    """Every case in the shared fixture, in both implementations.

    A change to gs1.py that breaks agreement with gs1.ts (or vice
    versa) fails here and in Vitest — the fixture is the mechanical
    check the 2026-11-06 review asked for, not a 'keep in sync'
    comment.
    """
    fx = _conformance()
    for case in fx["check_digit"]:
        assert gs1.gs1_check_digit(case["payload"]) == case["expected"]
    for case in fx["gtin"]:
        assert gs1.is_valid_gtin(case["code"]) is case["valid"]
        assert gs1.gtin_format(case["code"]) == case["format"]
        assert gs1.to_gtin14(case["code"]) == case["gtin14"]
    for case in fx["yymmdd"]:
        assert gs1._yymmdd_to_iso(case["value"]) == case["expected"]
    for case in fx["build"]:
        assert (
            gs1.build_digital_link(
                case["domain"],
                case["gtin"],
                batch_lot=case.get("batch_lot", ""),
                serial=case.get("serial", ""),
                expiry=case.get("expiry", ""),
                extra_ais=case.get("extra_ais"),
                link_type=case.get("link_type", ""),
            )
            == case["expected"]
        )
    for case in fx["parse"]:
        link = gs1.parse_digital_link(case["uri"])
        assert link.domain == case["domain"]
        assert link.gtin14 == case["gtin14"]
        assert link.batch_lot == case["batch_lot"]
        assert link.serial == case["serial"]
        assert link.expiry == case["expiry"]
        assert link.link_type == case["link_type"]
        assert link.extra_ais == case["extra_ais"]


# Nutella 3017620422003 (EAN-13) -> GTIN-14 03017620422003.
# Check digit: payload 0301762042200 -> 3 (verified against GS1 Mod-10).
NUTELLA = "3017620422003"
NUTELLA_GTIN14 = "03017620422003"


def test_yymmdd_rejects_impossible_days() -> None:
    # Feb 30 and Apr 31 are not dates: the raw value is kept, not
    # silently converted into a different real date (Mar 2 / May 1).
    assert gs1._yymmdd_to_iso("260230") == "260230"
    assert gs1._yymmdd_to_iso("260431") == "260431"
    assert gs1._yymmdd_to_iso("260228") == "2026-02-28"
    assert gs1._yymmdd_to_iso("271231") == "2027-12-31"
    assert gs1._yymmdd_to_iso("271200") == "2027-12 (end of month)"


def test_check_digit_and_format() -> None:
    assert gs1.gs1_check_digit("301762042200") == "3"
    assert gs1.is_valid_gtin(NUTELLA) is True
    assert gs1.is_valid_gtin("3017620422004") is False  # bad check digit
    assert gs1.gtin_format(NUTELLA) == "EAN-13"
    assert gs1.gtin_format("049000050103") == "UPC-A"
    assert gs1.gtin_format("123") == ""


def test_to_gtin14_pads_and_reconstructs() -> None:
    assert gs1.to_gtin14(NUTELLA) == NUTELLA_GTIN14
    assert gs1.to_gtin14("049000050103") == "00049000050103"
    # 11-digit UPC with the check digit stripped upstream
    # (04900005010 + reconstructed check digit 3).
    assert gs1.to_gtin14("04900005010") == "00049000050103"
    assert gs1.to_gtin14("not-a-code") == ""
    assert gs1.to_gtin14("3017620422004") == ""  # bad check digit, no GTIN-14


def test_build_and_parse_digital_link_roundtrip() -> None:
    uri = gs1.build_digital_link("id.brand.com", NUTELLA, batch_lot="LOT42", expiry="271231")
    assert uri == f"https://id.brand.com/01/{NUTELLA_GTIN14}/10/LOT42?17=271231"
    link = gs1.parse_digital_link(uri)
    assert link.domain == "id.brand.com"
    assert link.gtin14 == NUTELLA_GTIN14
    assert link.batch_lot == "LOT42"
    assert link.expiry == "271231"
    assert link.expiry_iso == "2027-12-31"
    assert link.to_uri() == uri


def test_parse_digital_link_rejects_bad_gtin() -> None:
    with pytest.raises(ValueError):
        gs1.parse_digital_link("https://id.brand.com/01/03017620422004")
    with pytest.raises(ValueError):
        gs1.parse_digital_link("https://id.brand.com/10/LOT42")
    with pytest.raises(ValueError):
        gs1.parse_digital_link("not-a-uri")


def test_product_derives_gtin14() -> None:
    product = Product(barcode=NUTELLA, barcode_normalized=NUTELLA, name="Nutella")
    assert product.gtin14 == NUTELLA_GTIN14
    assert product.gtin_format == "EAN-13"
    assert product.digital_link_uri == ""  # no resolver domain, no link
    with_resolver = Product(
        barcode=NUTELLA,
        barcode_normalized=NUTELLA,
        name="Nutella",
        resolver_domain="id.brand.com",
    )
    assert with_resolver.digital_link_uri == f"https://id.brand.com/01/{NUTELLA_GTIN14}"


def test_product_rejects_mismatched_gtin_and_link() -> None:
    with pytest.raises(ValueError):
        Product(barcode=NUTELLA, barcode_normalized=NUTELLA, name="x", gtin14="00000000000001")
    with pytest.raises(ValueError):
        Product(
            barcode=NUTELLA,
            barcode_normalized=NUTELLA,
            name="x",
            digital_link_uri="https://id.brand.com/01/00049000050103",
        )
