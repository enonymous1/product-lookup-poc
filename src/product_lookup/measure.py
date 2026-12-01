"""Measure a source set on a sample of barcodes before building on it.

This is the Nudger lesson as a command: run 100 unmatched codes
through the pipeline, report hit rate per source, and label the run
``degraded`` when throttling was active — a hit rate measured while
throttled is a collection failure, not a finding.
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from product_lookup.pipeline import lookup


@dataclass
class MeasureReport:
    total: int = 0
    found: int = 0
    degraded: int = 0
    by_source: Counter[str] = field(default_factory=Counter)
    misses: list[str] = field(default_factory=list)

    @property
    def hit_rate(self) -> float:
        return self.found / self.total if self.total else 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "total": self.total,
            "found": self.found,
            "hit_rate": round(self.hit_rate, 4),
            "degraded": self.degraded,
            "by_source": dict(self.by_source),
            "misses": self.misses,
        }


def read_codes(csv_path: Path, column: str = "barcode") -> list[str]:
    """Read barcodes from a CSV (``barcode`` column, or first column)."""
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames and column in reader.fieldnames:
            return [c for c in ((row.get(column) or "").strip() for row in reader) if c]
        handle.seek(0)
        rows = list(csv.reader(handle))
    if not rows:
        return []
    first = rows[0][0].strip().lower() if rows[0] else ""
    if first in ("barcode", "code", "upc", "gtin_upc"):
        rows = rows[1:]
    return [r[0].strip() for r in rows if r and r[0].strip()]


def measure(
    codes: list[str],
    *,
    dump_files: list[Path] | None = None,
    use_openfoodfacts: bool = True,
    db_path: Path | None = None,
    limit: int = 100,
) -> MeasureReport:
    report = MeasureReport()
    for code in codes[:limit]:
        report.total += 1
        product, degraded = lookup(
            code,
            dump_files=dump_files,
            use_openfoodfacts=use_openfoodfacts,
            db_path=db_path,
        )
        if degraded:
            report.degraded += 1
        if product is None:
            report.misses.append(code)
        else:
            report.found += 1
            report.by_source[product.source] += 1
    return report
