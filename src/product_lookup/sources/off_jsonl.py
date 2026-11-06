"""OpenFoodFacts JSONL dump reader.

The JSONL export is the same data as the MongoDB export — one JSON
object per line — published nightly at:

    https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz

(OFF's data page also lists a simplified Parquet export on Hugging
Face, ``openfoodfacts/product-database``; that one drops columns and
needs ``pyarrow``, so it stays out of this stdlib-only POC.)

Why JSONL instead of the CSV dump this POC already reads: the CSV is
a flat table, so category-specific data has to be reconstructed from
columns. A JSONL line carries name, brands, images, categories and
nutrients together in one structured object, which maps directly
onto the v2.1 dynamic layer (``properties`` / ``category``) instead
of being flattened away.

Field mapping (same product-dict shape the OFF API returns, verified
live 2026-11-06 — the JSONL line *is* that dict):
- ``code`` → barcode (digits only; rows with no code are skipped)
- ``product_name`` (fallback ``product_name_en``) → name.
  Rows with no name are skipped: a barcode with no name is not a
  product record (same nullable-field rule as the CSV reader).
- ``brands`` → brand; ``generic_name`` (fallback
  ``generic_name_en``) → description
- ``image_front_url`` (fallback ``image_url``) → image_url
- ``url`` (fallback ``https://world.openfoodfacts.org/product/<code>``)
  → source_url
- ``categories`` → ``category``: first comma-separated token, with
  its language tag stripped (``en:Spreads`` → ``Spreads``)
- properties: ``nutriscore_grade`` → "Nutri-Score" (upper-cased),
  ``quantity`` → "Quantity". Deliberately NOT mapped: ``nutriments``
  (hundreds of keys, needs its own schema decision) and the
  ``*_tags`` / ``*_hierarchy`` fields (redundant with the plain
  fields above).

Streaming only: the dump is multi-GB, so lines are read one at a
time and a malformed line is skipped, never fatal — one bad line
must not kill a multi-hour ingest. ``only_codes`` filters the same
way the CSV reader does, so ``measure`` / ``backfill`` on a sample
never have to load the whole file.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import Any

from product_lookup.schema import Product
from product_lookup.sources.local_dump import _matchable, _wanted_codes

OFF_JSONL_URL = "https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz"


def _open_text(source: Path) -> Iterator[str]:
    opener = gzip.open if source.suffix.lower() == ".gz" else open
    with opener(source, "rt", encoding="utf-8", errors="replace") as handle:
        yield from handle


def _real_text(value: Any) -> str:
    """OFF placeholder strings are not data: the dump literally
    contains ``"null"`` for missing categories and ``"unknown"`` for
    a missing Nutri-Score (verified live on the first 2 MB of the
    dump). Treat those as missing, like a blank."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    return "" if text.lower() in ("", "null") else text


def _first_category(raw: Any) -> str:
    first = _real_text(raw)
    if not first:
        return ""
    first = first.split(",")[0].strip()
    # OFF tags carry a language prefix: "en:Spreads" -> "Spreads".
    if ":" in first:
        first = first.split(":", 1)[1].strip()
    return "" if first.lower() == "null" else first


def _properties(raw: dict[str, Any]) -> list[dict[str, str]]:
    props: list[dict[str, str]] = []
    grade = _real_text(raw.get("nutriscore_grade")).upper()
    # Only a real A–E grade becomes a property; "unknown" (and any
    # other placeholder) is dropped, not stored as a value.
    if len(grade) == 1 and grade in "ABCDE":
        props.append({"name": "Nutri-Score", "value": grade})
    quantity = _real_text(raw.get("quantity"))
    if quantity:
        props.append({"name": "Quantity", "value": quantity})
    return props


def product_from_off_json(raw: dict[str, Any]) -> Product | None:
    """Map one OFF JSONL product object to a Product; None when unusable."""
    code = raw.get("code")
    if not isinstance(code, str) or not code.strip():
        return None
    name = _real_text(raw.get("product_name")) or _real_text(raw.get("product_name_en"))
    if not name:
        return None
    return Product.from_raw(
        code.strip(),
        {
            "name": name,
            "brand": _real_text(raw.get("brands")),
            "description": _real_text(raw.get("generic_name"))
            or _real_text(raw.get("generic_name_en")),
            "image_url": raw.get("image_front_url") or raw.get("image_url") or "",
            "source_url": raw.get("url")
            or f"https://world.openfoodfacts.org/product/{code.strip()}",
            "category": _first_category(raw.get("categories")),
            "additionalProperty": _properties(raw),
            "confidence": 1.0,
        },
        source="opf_dump",
    )


def is_off_jsonl(source: Path) -> bool:
    """True when the first non-blank line parses as an OFF product object."""
    try:
        for line in _open_text(source):
            if not line.strip():
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                return False
            return isinstance(parsed, dict) and isinstance(parsed.get("code"), str)
    except (OSError, UnicodeDecodeError):
        return False
    return False


def iter_off_jsonl_products(
    source: Path, only_codes: Collection[str] | None = None
) -> Iterator[Product]:
    """Yield Products from an OFF JSONL[.gz] dump, streaming, filtered."""
    wanted = _wanted_codes(only_codes)
    for line in _open_text(source):
        if not line.strip():
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(parsed, dict):
            continue
        code = parsed.get("code")
        if not isinstance(code, str) or not code.strip():
            continue
        if wanted is not None and not _matchable(code.strip(), wanted):
            continue
        product = product_from_off_json(parsed)
        if product is not None:
            yield product
