"""Offline sources: OpenFoodFacts / Open Products Facts CSV dumps + USDA zips.

Adapted from the 208-scan matcher's ``comparison.py`` (same column
shapes, same first-file-wins rule), reduced to the fields this POC
needs. No network, no key, no rate limit — the dumps are downloaded
once by hand and parsed locally.

Supported inputs (detected by shape, not by filename):
- ``off``: OFF / OPF CSV, tab- or comma-separated, ``code`` column;
  ``product_name`` / ``brands`` optional. ``.gz`` supported.
- ``off_jsonl``: OFF JSONL dump, one JSON product object per line
  (``.jsonl`` or ``.jsonl.gz``); see ``sources/off_jsonl.py`` for
  the field mapping. Richer than the CSV — it carries images,
  categories and Nutri-Score, mapped onto the v2.1 dynamic layer.
- ``usda_zip``: FoodData Central zip with ``branded_food.csv``
  (``gtin_upc`` + brand) joined to ``food.csv`` descriptions by
  ``fdc_id``; falls back to ``short_description`` with no ``food.csv``.
- ``usda_csv``: an unpacked ``branded_food.csv`` on its own.

First file wins on duplicate codes, within and across files, so
overlapping dumps never inflate a count. Rows with no name are
skipped: a barcode with no name is not a product record.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import sys
import zipfile
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

if TYPE_CHECKING:
    from product_lookup.schema import Product

# Real dumps carry single fields past csv's 128 KB default. Capped,
# not sys.maxsize: the limit is a C long, 32-bit on Windows, where
# sys.maxsize overflows it (Linux hid this until a Windows run died
# at import — see 208-scan comparison.py).
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


class DumpError(ValueError):
    """A dump file is missing or in an unrecognized shape."""


def _digits(text: str) -> str:
    return re.sub(r"[^0-9]", "", text)


def _matchable(cell: str, wanted: set[str]) -> bool:
    digits = _digits(cell)
    return cell in wanted or (bool(digits) and (digits.lstrip("0") or "0") in wanted)


def _wanted_codes(codes: Collection[str] | None) -> set[str] | None:
    if codes is None:
        return None
    wanted: set[str] = set()
    for code in codes:
        text = str(code).strip()
        if not text:
            continue
        wanted.add(text)
        digits = _digits(text)
        if digits:
            wanted.add(digits.lstrip("0") or "0")
            wanted.add(digits.zfill(13))
    return wanted


@contextmanager
def _dump_text(source: Path) -> Iterator[TextIO]:
    opener = gzip.open if source.suffix.lower() == ".gz" else open
    with (
        opener(source, "rb") as raw,
        io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="") as text,
    ):
        yield text


def _sniff_delimiter(first_line: str) -> str:
    return "\t" if first_line.count("\t") >= first_line.count(",") else ","


def _normalize_header(header: list[str]) -> list[str]:
    return [h.strip().strip('"').lower() for h in header]


def detect_format(source: Path) -> str:
    """Return ``off`` | ``off_jsonl`` | ``usda_zip`` | ``usda_csv``; raise DumpError otherwise."""
    if not source.exists():
        raise DumpError(f"Dump file not found: {source}")
    if source.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(source) as zf:
                names = zf.namelist()
        except zipfile.BadZipFile as exc:
            raise DumpError(f"Not a valid zip file: {source}") from exc
        if any(n.split("/")[-1] == "branded_food.csv" for n in names):
            return "usda_zip"
        raise DumpError(f"USDA zip needs a branded_food.csv entry: {source}; found: {names}")
    with _dump_text(source) as text:
        # Read the whole first non-blank line, not a fixed-size
        # sample: a real OFF JSONL record runs ~33 KB, and the old
        # 8192-char window truncated it, so json.loads failed and a
        # valid dump raised DumpError ("no 'code' field"). One line is
        # one record, the same unit the streaming readers handle.
        first_line = ""
        for line in text:
            if line.strip():
                first_line = line
                break
    # JSONL first: a JSON object line is not a CSV header, and the
    # CSV sniff below would misread it. (Inline here, not via
    # off_jsonl.is_off_jsonl — that module imports from this one.)
    if first_line.lstrip().startswith("{"):
        try:
            parsed = json.loads(first_line)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict) and isinstance(parsed.get("code"), str):
            return "off_jsonl"
        raise DumpError(f"Dump starts with JSON but no 'code' field: {source}")
    reader = csv.reader(io.StringIO(first_line), delimiter=_sniff_delimiter(first_line))
    names = _normalize_header(next(reader, []))
    if "gtin_upc" in names:
        return "usda_csv"
    if "code" in names:
        return "off"
    raise DumpError(
        f"Dump needs a 'code' column (USDA files use 'gtin_upc'): {source}; "
        f"found: {first_line.strip()}"
    )


def _column_index(names: list[str], wanted: str) -> int:
    return names.index(wanted) if wanted in names else -1


def iter_off_rows(
    source: Path, only_codes: Collection[str] | None = None
) -> Iterator[tuple[str, str, str]]:
    """Yield (code, product_name, brands) from an OFF/OPF CSV dump."""
    wanted = _wanted_codes(only_codes)
    with _dump_text(source) as text:
        sample = text.read(8192)
        text.seek(0)
        first_line = sample.splitlines()[0] if sample else ""
        reader = csv.reader(text, delimiter=_sniff_delimiter(first_line))
        header = next(reader, None)
        if header is None:
            raise DumpError(f"Dump file is empty: {source}")
        names = _normalize_header(header)
        if "code" not in names:
            raise DumpError(f"Dump needs a 'code' column: {source}; found: {names}")
        code_idx = names.index("code")
        name_idx = _column_index(names, "product_name")
        brands_idx = _column_index(names, "brands")
        for row in reader:
            if len(row) <= code_idx:
                continue
            cell = row[code_idx].strip()
            if wanted is not None and not _matchable(cell, wanted):
                continue
            name = row[name_idx].strip() if name_idx >= 0 and len(row) > name_idx else ""
            brands = row[brands_idx].strip() if brands_idx >= 0 and len(row) > brands_idx else ""
            if name:
                yield (cell, name, brands)


def iter_usda_csv_rows(
    source: Path, only_codes: Collection[str] | None = None
) -> Iterator[tuple[str, str, str]]:
    """Yield (gtin_upc, name, brand) from an unpacked branded_food.csv."""
    wanted = _wanted_codes(only_codes)
    with _dump_text(source) as text:
        reader = csv.DictReader(text)
        fields = [f.strip().strip('"').lower() for f in (reader.fieldnames or [])]
        if "gtin_upc" not in fields:
            raise DumpError(f"USDA file needs a 'gtin_upc' column: {source}")
        for row in reader:
            gtin = (row.get("gtin_upc") or "").strip()
            if not gtin:
                continue
            if wanted is not None and not _matchable(gtin, wanted):
                continue
            name = (row.get("short_description") or "").strip()
            brand = (row.get("brand_name") or "").strip() or (row.get("brand_owner") or "").strip()
            if name:
                yield (gtin, name, brand)


def iter_usda_zip_rows(
    source: Path, only_codes: Collection[str] | None = None
) -> Iterator[tuple[str, str, str]]:
    """Yield (gtin_upc, description, brand) from a USDA branded-food zip."""
    wanted = _wanted_codes(only_codes)
    with zipfile.ZipFile(source) as zf:
        names = zf.namelist()
        branded = next((n for n in names if n.split("/")[-1] == "branded_food.csv"), None)
        if branded is None:
            raise DumpError(f"USDA zip needs a branded_food.csv entry: {source}")
        food = next((n for n in names if n.split("/")[-1] == "food.csv"), None)
        kept: dict[str, tuple[str, str, str]] = {}
        with zf.open(branded) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
            for row in csv.DictReader(text):
                gtin = (row.get("gtin_upc") or "").strip()
                if not gtin or gtin in kept:
                    continue
                if wanted is not None and not _matchable(gtin, wanted):
                    continue
                brand = (row.get("brand_name") or "").strip() or (
                    row.get("brand_owner") or ""
                ).strip()
                kept[gtin] = (
                    (row.get("fdc_id") or "").strip(),
                    brand,
                    (row.get("short_description") or "").strip(),
                )
        descriptions: dict[str, str] = {}
        if food is not None:
            wanted_fdc = {fdc for fdc, _, _ in kept.values() if fdc}
            with zf.open(food) as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
                for row in csv.DictReader(text):
                    fdc = (row.get("fdc_id") or "").strip()
                    if fdc in wanted_fdc:
                        descriptions[fdc] = (row.get("description") or "").strip()
        for gtin, (fdc, brand, short) in kept.items():
            name = descriptions.get(fdc, "") or short
            if name:
                yield (gtin, name, brand)


def iter_dump_products(
    source: Path, only_codes: Collection[str] | None = None
) -> Iterator[Product]:
    """Yield Products from any supported dump, first file wins per code.

    JSONL dumps yield their full mapped Product (image, category,
    properties). CSV / USDA dumps yield the flat (code, name, brand)
    rows as Products with confidence 1.0. Callers that index several
    files must dedupe by ``barcode_normalized`` themselves.
    """
    from product_lookup.schema import Product, normalize_barcode

    fmt = detect_format(source)
    if fmt == "off_jsonl":
        # Deferred import: off_jsonl imports the _wanted_codes /
        # _matchable helpers from this module, so a top-level import
        # would be circular. Same reason Product is imported here.
        from product_lookup.sources.off_jsonl import iter_off_jsonl_products

        yield from iter_off_jsonl_products(source, only_codes)
        return
    for code, name, brand in iter_dump_rows(source, only_codes):
        key = normalize_barcode(code)
        if key and name:
            yield Product(
                barcode=code,
                barcode_normalized=key,
                name=name,
                brand=brand,
                source="usda" if fmt.startswith("usda") else "opf_dump",
                # Local path is NOT a URL (and Product rejects non-http
                # source_url): provenance lives in the manifest, and
                # ingest_dump stamps the --url here when one is given.
                source_url="",
                confidence=1.0,
            )


def iter_dump_rows(
    source: Path, only_codes: Collection[str] | None = None
) -> Iterator[tuple[str, str, str]]:
    """Yield normalized (code, name, brand) rows from any supported dump."""
    fmt = detect_format(source)
    if fmt == "usda_zip":
        yield from iter_usda_zip_rows(source, only_codes)
    elif fmt == "usda_csv":
        yield from iter_usda_csv_rows(source, only_codes)
    elif fmt == "off_jsonl":
        # JSONL has no flat rows: the product iterator is the API.
        # Keep this function tuple-shaped for its CSV/USDA callers.
        from product_lookup.sources.off_jsonl import iter_off_jsonl_products

        for product in iter_off_jsonl_products(source, only_codes):
            yield (product.barcode, product.name, product.brand)
    else:
        yield from iter_off_rows(source, only_codes)
