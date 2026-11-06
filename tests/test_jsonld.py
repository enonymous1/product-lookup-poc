from __future__ import annotations

import pytest

from product_lookup.schema import Link, Product, PropertyValue, canonical_property_name

# The iPhone example from the schema discussion — with its check digit
# CORRECTED: 00888462052206 fails Mod-10 (correct digit is 7), so the
# valid GTIN-14 used here is 00888462052207.
IPHONE_GTIN14 = "00888462052207"


def _iphone() -> Product:
    return Product(
        barcode=IPHONE_GTIN14,
        barcode_normalized=IPHONE_GTIN14,
        name="Apple iPhone 13 - 128GB Midnight",
        description="6.1-inch Super Retina XDR display, A15 Bionic chip...",
        brand="Apple",
        image_url="https://example.com/images/iphone13.jpg",
        category="Smartphone",
        sku="APL-IPH-13-128-BLK",
        mpn="MLDU3LL/A",
        properties=(
            PropertyValue(name="Storage Capacity", value="128", unit_text="GB"),
            PropertyValue(name="Screen Size", value="6.1", unit_text="Inches"),
            PropertyValue(name="Color", value="Midnight"),
        ),
        links=(
            Link(
                link_type="gs1:instructions",
                url="https://support.apple.com/manuals/iphone",
            ),
            Link(
                link_type="gs1:sustainabilityInfo",
                url="https://apple.com/environment/reports",
            ),
        ),
        source="user_contribution",
        fetched_at="2026-11-06T00:00:00+00:00",
        updated_at="2026-11-06T00:00:00+00:00",
    )


def test_canonical_property_names_collapse_aliases() -> None:
    assert canonical_property_name("storage") == "Storage Capacity"
    assert canonical_property_name("  STORAGE_CAPACITY ") == "Storage Capacity"
    assert canonical_property_name("colour") == "Color"
    assert canonical_property_name("screen size") == "Screen Size"
    assert canonical_property_name("battery life") == "Battery Life"


def test_property_value_unit_codes() -> None:
    assert PropertyValue(name="Screen Size", value="6.1", unit_text="Inches").unit_code == "INH"
    assert PropertyValue(name="Weight", value="174", unit_text="g").unit_code == "GRM"
    # Storage units have no Rec 20 code in the map: unitText only, no invented code.
    assert PropertyValue(name="Storage Capacity", value="128", unit_text="GB").unit_code == ""
    with pytest.raises(ValueError):
        PropertyValue(name="", value="128")
    with pytest.raises(ValueError):
        PropertyValue(name="Storage Capacity", value="")


def test_link_requires_prefixed_type_and_http_url() -> None:
    assert Link(link_type="gs1:pip", url="https://example.com/p").link_type == "gs1:pip"
    with pytest.raises(ValueError):
        Link(link_type="instructions", url="https://example.com/p")
    with pytest.raises(ValueError):
        Link(link_type="gs1:pip", url="ftp://example.com/p")


def test_to_jsonld_matches_example_shape() -> None:
    doc = _iphone().to_jsonld()
    assert doc["@context"] == ["https://schema.org/", {"gs1": "https://gs1.org/voc/"}]
    assert doc["@type"] == ["Product", "gs1:Product"]
    assert doc["gtin14"] == IPHONE_GTIN14
    assert doc["sku"] == "APL-IPH-13-128-BLK"
    assert doc["name"] == "Apple iPhone 13 - 128GB Midnight"
    assert doc["brand"] == {"@type": "Brand", "name": "Apple"}
    assert doc["image"] == "https://example.com/images/iphone13.jpg"
    assert doc["category"] == "Smartphone"
    assert doc["additionalProperty"] == [
        {"@type": "PropertyValue", "name": "Storage Capacity", "value": "128", "unitText": "GB"},
        {
            "@type": "PropertyValue",
            "name": "Screen Size",
            "value": "6.1",
            "unitText": "Inches",
            "unitCode": "INH",
        },
        {"@type": "PropertyValue", "name": "Color", "value": "Midnight"},
    ]
    assert doc["gs1:hasLink"] == [
        {
            "@type": "gs1:Link",
            "gs1:linkType": "gs1:instructions",
            "url": "https://support.apple.com/manuals/iphone",
        },
        {
            "@type": "gs1:Link",
            "gs1:linkType": "gs1:sustainabilityInfo",
            "url": "https://apple.com/environment/reports",
        },
    ]
    assert doc["metadata"] == {
        "created_at": "2026-11-06T00:00:00+00:00",
        "updated_at": "2026-11-06T00:00:00+00:00",
        "data_source": "user_contribution",
    }


def test_to_jsonld_omits_empty_fields() -> None:
    doc = Product(
        barcode="3017620422003", barcode_normalized="3017620422003", name="Nutella"
    ).to_jsonld()
    assert "sku" not in doc
    assert "mpn" not in doc
    assert "additionalProperty" not in doc
    assert "gs1:hasLink" not in doc
    assert "description" not in doc
    assert doc["gtin14"] == "03017620422003"
    # A legacy JSON parser can still read gtin14 + name, ignoring @context.
    assert doc["name"] == "Nutella"


def test_from_raw_parses_additional_property_and_links() -> None:
    product = Product.from_raw(
        "00888462052207",
        {
            "name": "Apple iPhone 13",
            "additionalProperty": [
                {"name": "storage", "value": "128", "unitText": "GB"},
                {"name": "", "value": "dropped"},
                {"name": "Screen Size", "value": "6.1", "unitText": "Inches"},
            ],
            "gs1:hasLink": [
                {"gs1:linkType": "gs1:pip", "url": "https://example.com/pip"},
                {"link_type": "nope", "url": "https://example.com/x"},
            ],
            "sku": "APL-IPH-13-128-BLK",
        },
        source="generic_web",
    )
    assert [p.name for p in product.properties] == ["Storage Capacity", "Screen Size"]
    assert [link.link_type for link in product.links] == ["gs1:pip"]
    assert product.sku == "APL-IPH-13-128-BLK"


def test_store_roundtrips_dynamic_layer(tmp_path) -> None:
    from product_lookup.store import lookup_db, open_db, upsert

    conn = open_db(tmp_path / "products.db")
    assert upsert(conn, _iphone()) is True
    back = lookup_db(conn, "00888462052207")
    assert back is not None
    assert back == _iphone()
    assert back.to_jsonld()["additionalProperty"][0]["name"] == "Storage Capacity"
    # fetched_at (created_at) is preserved on the round trip.
    assert back.fetched_at == "2026-11-06T00:00:00+00:00"


def test_generic_web_maps_additional_property() -> None:
    from product_lookup.sources.generic_web import extract_product

    page = """<html><head><script type="application/ld+json">
    {"@type": "Product", "name": "Test Phone", "sku": "TEST-1",
     "additionalProperty": [
       {"@type": "PropertyValue", "name": "storage", "value": "128", "unitText": "GB"}
     ]}
    </script></head><body></body></html>"""
    found = extract_product(page)
    assert found is not None
    assert found["sku"] == "TEST-1"
    assert found["additionalProperty"][0]["name"] == "storage"
    product = Product.from_raw("00888462052207", found, source="generic_web")
    assert product.properties[0].name == "Storage Capacity"
