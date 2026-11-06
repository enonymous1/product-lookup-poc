"""OpenFoodFacts API source (free, no key, food-only, no pricing).

Live shape, verified 2026-11-06 against
``https://world.openfoodfacts.org/api/v2/product/3017620422003.json``:
the body is a dict, ``status`` is ``1`` on a hit, and the product is
in the ``product`` dict (``product_name``, ``brands``,
``image_front_url`` / ``image_url``, ``url``). Anything else — a
``status`` other than 1, a non-dict body, a missing product — is a
miss, not an error to paper over.

Pacing lives in this client (1 req/s, per-endpoint sleep), not in
callers, so every caller inherits it. A 429 / backoff during a run
marks that run's output ``degraded`` — a hit rate measured while
throttled is a collection failure, not a finding.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from product_lookup.schema import Product, _clean_text, _clean_url, normalize_barcode

OFF_API = "https://world.openfoodfacts.org/api/v2/product"
OFF_FIELDS = "product_name,brands,image_url,image_front_url,url"
USER_AGENT = "product-lookup-poc/0.1.0 (private offline proof of concept)"
MIN_INTERVAL_SECONDS = 1.0

_last_call: float = 0.0


def _pace() -> None:
    global _last_call
    now = time.monotonic()
    wait = MIN_INTERVAL_SECONDS - (now - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def fetch_raw(code: str, timeout: float = 10.0) -> tuple[dict[str, Any] | None, bool]:
    """Fetch the raw OFF product dict. Returns (product, degraded).

    ``degraded`` is True when the request was throttled (HTTP 429) or
    hit a transient 5xx — the caller must label, not trust, that run.
    """
    _pace()
    url = f"{OFF_API}/{code}.json?fields={OFF_FIELDS}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw: Any = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return None, exc.code in (429, 500, 502, 503, 504)
    except Exception:
        return None, False
    if not isinstance(raw, dict) or raw.get("status") != 1:
        return None, False
    product = raw.get("product")
    return (product if isinstance(product, dict) else None), False


def lookup(code: str) -> Product | None:
    """Look one barcode up on OpenFoodFacts; None on a miss."""
    product, degraded = fetch_raw(code)
    if product is None:
        return None
    name = _clean_text(product.get("product_name"))
    if not name:
        return None
    return Product(
        barcode=str(code).strip(),
        barcode_normalized=normalize_barcode(code),
        name=name,
        brand=_clean_text(product.get("brands")),
        image_url=_clean_url(product.get("image_front_url") or product.get("image_url")),
        source_url=_clean_url(product.get("url"))
        or f"https://world.openfoodfacts.org/product/{code}",
        source="openfoodfacts",
        confidence=1.0,
        degraded=degraded,
    )
