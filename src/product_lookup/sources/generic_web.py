"""Generic web extraction — JSON-LD / Open Graph only, no per-site logic.

This is deliberately the *last* live source, not the first. It reads
only the standard markup any product page already publishes:

- ``<script type="application/ld+json">`` with ``@type: Product``
  (``name``, ``brand``, ``description``, ``image``)
- Open Graph ``og:title`` / ``og:description`` / ``og:image``

No per-site selectors, no login, no evasion, no identity masking.
``robots.txt`` is checked first (``urllib.robotparser``) and a
disallow is a miss, not something to work around. Pacing (1 req/s)
lives in this client. A 429 marks the result degraded.

Only use this against pages whose terms allow automated access for
personal use, and only for the barcodes you own / stock. When in
doubt, leave the source off — the dumps + OFF cover most codes.
"""

from __future__ import annotations

import html
import json
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from typing import Any

from product_lookup import USER_AGENT as _BASE_USER_AGENT
from product_lookup.pacing import Pacer
from product_lookup.schema import Product, clean_text, clean_url

# Generic web is the only client that identifies itself further:
# the shared UA plus a note that this is personal use, not a crawl.
USER_AGENT = f"{_BASE_USER_AGENT} (personal use only)"
MIN_INTERVAL_SECONDS = 1.0
MAX_BYTES = 2_000_000

# One shared pacer for this client (see pacing.py): 1 req/s.
_pacer = Pacer(MIN_INTERVAL_SECONDS)


def _pace() -> None:
    _pacer.wait()


def robots_allowed(url: str, timeout: float = 10.0) -> bool:
    """True when robots.txt allows this URL (or cannot be fetched)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = urllib.robotparser.RobotFileParser(robots_url)
    try:
        parser.read()
    except Exception:
        return True
    return parser.can_fetch(USER_AGENT, url)


class _ProductPageParser(HTMLParser):
    """Collect JSON-LD Product blocks + Open Graph tags from one page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.json_ld: list[dict[str, Any]] = []
        self.og: dict[str, str] = {}
        self._in_json_ld = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = dict(attrs)
        if tag == "script" and data.get("type") == "application/ld+json":
            self._in_json_ld = True
            self._buf = []
        if tag == "meta":
            prop = data.get("property") or data.get("name") or ""
            content = data.get("content") or ""
            if prop.startswith("og:") and content:
                self.og[prop] = content

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_json_ld:
            self._in_json_ld = False
            try:
                parsed: Any = json.loads("".join(self._buf))
            except json.JSONDecodeError:
                return
            candidates = parsed if isinstance(parsed, list) else [parsed]
            for item in candidates:
                if isinstance(item, dict):
                    graph = item.get("@graph")
                    if isinstance(graph, list):
                        self.json_ld.extend([g for g in graph if isinstance(g, dict)])
                    else:
                        self.json_ld.append(item)


def _product_from_json_ld(blocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    for block in blocks:
        types = block.get("@type")
        type_names = types if isinstance(types, list) else [types]
        if "Product" not in type_names:
            continue
        brand = block.get("brand")
        if isinstance(brand, dict):
            brand = brand.get("name", "")
        image = block.get("image")
        if isinstance(image, list):
            image = image[0] if image else ""
        if isinstance(image, dict):
            image = image.get("url", "")
        return {
            "name": block.get("name"),
            "brand": brand,
            "description": block.get("description"),
            "image_url": image,
            # Dynamic layer, passed through as-is: Product.from_raw /
            # __post_init__ canonicalizes names and drops bad entries.
            "additionalProperty": block.get("additionalProperty"),
            "sku": block.get("sku"),
            "mpn": block.get("mpn"),
            "category": block.get("category"),
        }
    return None


def extract_product(page_html: str) -> dict[str, Any] | None:
    """Extract a product record from page HTML; None when none is found."""
    parser = _ProductPageParser()
    parser.feed(page_html)
    found = _product_from_json_ld(parser.json_ld)
    if found and clean_text(found.get("name")):
        return found
    # Open Graph fallback: title + image only, lower confidence.
    title = clean_text(parser.og.get("og:title"))
    if title:
        return {
            "name": title,
            "brand": "",
            "description": parser.og.get("og:description", ""),
            "image_url": parser.og.get("og:image", ""),
            "_og_only": True,
        }
    return None


class Throttled(Exception):
    """Raised when a fetch is rate-limited; the run is degraded, not empty.

    Public on purpose: the pipeline catches it across modules, and
    catching another module's private exception is a smell.
    """

    def __init__(self, url: str, status: int) -> None:
        super().__init__(f"throttled ({status}) fetching {url}")
        self.url = url
        self.status = status


def lookup_url(code: str, url: str, timeout: float = 15.0) -> Product | None:
    """Fetch one URL for one barcode; None on miss / disallow / error."""
    # S310 fix (v0.5.1): the URL is caller-supplied, so only http(s)
    # may reach urlopen — a file:// URL must never be fetched.
    # robots_allowed enforces the same scheme check for robots.txt.
    if not robots_allowed(url, timeout=timeout):
        return None
    _pace()
    # Scheme checked above (http(s) only) — see the S310 noqa below.
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            content_type = response.headers.get_content_type()
            if content_type != "text/html":
                return None
            page = response.read(MAX_BYTES).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        # 429 / 5xx is throttling, not a miss: raise so the pipeline
        # can mark the run degraded instead of counting a false miss.
        if exc.code in (429, 500, 502, 503, 504):
            raise Throttled(url, exc.code) from exc
        return None
    except (urllib.error.URLError, OSError, ValueError):
        # Network / read failure is a miss for this URL, not a crash
        # of the whole backfill. (Deliberately narrow: a programming
        # error inside this function should still surface.)
        return None
    found = extract_product(page)
    if found is None or not clean_text(found.get("name")):
        return None
    og_only = bool(found.pop("_og_only", False))
    # JSON-LD is embedded in HTML, so entities can survive in any of
    # the text fields — unescape all three, not just the name.
    return Product.from_raw(
        str(code).strip(),
        {
            "name": html.unescape(clean_text(found.get("name"))),
            "brand": html.unescape(clean_text(found.get("brand"))),
            "description": html.unescape(clean_text(found.get("description"))),
            "image_url": clean_url(found.get("image_url")),
            "source_url": url,
            "additionalProperty": found.get("additionalProperty"),
            "sku": found.get("sku"),
            "mpn": found.get("mpn"),
            "category": found.get("category"),
            "confidence": 0.6 if og_only else 0.8,
        },
        source="generic_web",
    )
