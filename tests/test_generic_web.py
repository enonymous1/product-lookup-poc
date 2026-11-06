from __future__ import annotations

from product_lookup.sources.generic_web import extract_product

JSON_LD_PAGE = """<html><head>
<script type="application/ld+json">
{"@context": "https://schema.org", "@type": "Product",
 "name": "Test Cola 500ml", "brand": {"@type": "Brand", "name": "Acme"},
 "description": "Fizzy drink", "image": "https://example.com/cola.jpg"}
</script>
<meta property="og:title" content="Fallback Title">
</head><body></body></html>"""

OG_ONLY_PAGE = """<html><head>
<meta property="og:title" content="OG Only Drink">
<meta property="og:description" content="From OG tags">
<meta property="og:image" content="https://example.com/og.jpg">
</head><body></body></html>"""

NO_PRODUCT_PAGE = "<html><head><title>Nothing here</title></head><body>hi</body></html>"


def test_json_ld_product_wins_over_og() -> None:
    found = extract_product(JSON_LD_PAGE)
    assert found is not None
    assert found["name"] == "Test Cola 500ml"
    assert found["brand"] == "Acme"
    assert found["image_url"] == "https://example.com/cola.jpg"


def test_og_fallback_when_no_json_ld() -> None:
    found = extract_product(OG_ONLY_PAGE)
    assert found is not None
    assert found["name"] == "OG Only Drink"
    assert found.get("_og_only") is True


def test_no_product_returns_none() -> None:
    assert extract_product(NO_PRODUCT_PAGE) is None
