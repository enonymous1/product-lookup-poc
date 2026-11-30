from __future__ import annotations

from product_lookup.sources.generic_web import extract_product, lookup_url, robots_allowed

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


def test_non_http_url_is_never_fetched() -> None:
    # S310 fix (v0.5.1): a caller-supplied file:// URL must be a miss,
    # not a local file read — and robots_allowed must not build a
    # robots URL out of it either. No network is touched here.
    assert robots_allowed("file:///etc/passwd") is False
    assert robots_allowed("ftp://example.com/x") is False
    assert lookup_url("3017620422003", "file:///etc/passwd") is None
