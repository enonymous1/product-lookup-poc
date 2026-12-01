"""Measure barcode coverage in a MusicBrainz JSON release dump — before building on it.

This is the Nudger lesson as a script: count first, build later. It streams
the dump without extracting or loading it, and reports how many releases
carry a barcode, how many of those barcodes are valid GTINs, how many
*distinct* valid barcodes there are (the same barcode appears on many
reissues, so first-wins dedupe matters), and a few sample rows.

The dump (verified 2026-12-01, snapshot 20261128-001001):

    https://data.musicbrainz.org/pub/musicbrainz/data/json-dumps/<date>/release.tar.xz

It is a *tarball*, not a bare ``.jsonl.xz``: ``release.tar.xz`` is
~23.6 GB compressed and holds one JSONL member, ``mbdump/release``,
~373 GB decompressed — one JSON object per line, ``barcode`` / ``title`` /
``artist-credit`` / ``date`` / ``country`` / ``status``. The script opens
the member inside the tar and streams it; nothing is written to disk
except the optional ``--output`` report. Core data is CC0.

Because the member is ~373 GB, a full run takes hours. Start with
``--limit`` (e.g. 100_000 releases) for a quick estimate, then decide
whether a full run is worth it.

Usage (from the repo root, Windows PowerShell):

    python scripts\\measure_musicbrainz.py data\\release.tar.xz --limit 100000
    python scripts\\measure_musicbrainz.py data\\release.tar.xz --output data\\mb-measure.json

A plain ``.jsonl`` / ``.jsonl.xz`` / ``.jsonl.gz`` file is also accepted
(useful for a small sample), as is a ``.tar.gz`` / ``.tar.bz2`` holding
a ``release`` member. Progress goes to stderr, the JSON report to
stdout, so ``> report.json`` captures clean JSON.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import lzma
import sys
import tarfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, TextIO

# The script is run from a checkout, not installed: make the package
# importable without `pip install -e .` (harmless when installed).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from product_lookup.gs1 import is_valid_gtin  # noqa: E402

RELEASE_MEMBER = "mbdump/release"


class _TarTextIO(io.TextIOWrapper):
    """Text stream over one tar member; closing it closes the archive too."""

    def __init__(self, raw: Any, archive: tarfile.TarFile) -> None:
        super().__init__(raw, encoding="utf-8", errors="replace", newline="")
        self._archive = archive

    def close(self) -> None:
        try:
            super().close()
        finally:
            self._archive.close()


def _primary_artist(record: dict[str, Any]) -> str:
    """First artist-credit name: ``name`` on the credit, else the nested artist."""
    credits = record.get("artist-credit")
    if not isinstance(credits, list) or not credits:
        return ""
    first = credits[0]
    if not isinstance(first, dict):
        return ""
    name = first.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    artist = first.get("artist")
    if isinstance(artist, dict):
        name = artist.get("name")
        if isinstance(name, str):
            return name.strip()
    return ""


def open_release_text(path: Path) -> TextIO:
    """Open the release JSONL stream inside *path*, whatever its wrapping.

    Tarball (``.tar.xz`` / ``.tar.gz`` / ``.tar.bz2`` / ``.tar``): the
    ``mbdump/release`` member, or any member ending in ``/release``,
    or a ``.jsonl`` member. Single file: ``.xz`` / ``.gz`` / plain.
    Raises ValueError when no release stream can be found.
    """
    name = path.name.lower()
    if tarfile.is_tarfile(path) or name.endswith((".tar.xz", ".tar.gz", ".tar.bz2", ".tar")):
        # No `with`: the archive must stay open while the caller
        # streams the member through the returned TextIOWrapper
        # (closing the wrapper closes the archive — see _TarTextIO).
        archive = tarfile.open(path, "r:*")  # noqa: SIM115
        try:
            member = None
            for candidate in archive:
                if not candidate.isfile():
                    continue
                if candidate.name == RELEASE_MEMBER or candidate.name.endswith("/release"):
                    member = candidate
                    break
                if candidate.name.endswith(".jsonl") and member is None:
                    member = candidate
            if member is None:
                raise ValueError(f"no release JSONL member in tarball: {path}")
            raw = archive.extractfile(member)
            if raw is None:  # pragma: no cover - tarfile contract
                raise ValueError(f"cannot read member {member.name} in tarball: {path}")
            return _TarTextIO(raw, archive)
        except Exception:
            archive.close()
            raise
    if name.endswith(".xz"):
        return io.TextIOWrapper(
            lzma.open(path, "rb"), encoding="utf-8", errors="replace", newline=""
        )
    if name.endswith(".gz"):
        return io.TextIOWrapper(
            gzip.open(path, "rb"), encoding="utf-8", errors="replace", newline=""
        )
    return path.open("r", encoding="utf-8", errors="replace", newline="")


def measure_release_stream(
    text: TextIO,
    *,
    limit: int = 0,
    sample_count: int = 5,
    progress_every: int = 200_000,
) -> dict[str, Any]:
    """Count barcode coverage over a release JSONL stream.

    ``limit`` stops after that many lines (0 = whole stream).
    Progress goes to stderr; the return value is the JSON-able report.
    Distinct valid barcodes are held in memory (each is a short
    string; ~10M distinct is under a gigabyte).
    """
    total = 0
    bad_lines = 0
    with_barcode = 0
    valid_gtin = 0
    lengths: Counter[str] = Counter()
    distinct: set[str] = set()
    invalid_examples: list[str] = []
    samples: list[dict[str, str]] = []
    started = time.monotonic()
    for line in text:
        if not line.strip():
            continue
        total += 1
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            bad_lines += 1
            continue
        if not isinstance(record, dict):
            bad_lines += 1
            continue
        barcode = record.get("barcode")
        barcode = barcode.strip() if isinstance(barcode, str) else ""
        if barcode:
            with_barcode += 1
            lengths[str(len(barcode))] += 1
            if is_valid_gtin(barcode):
                valid_gtin += 1
                distinct.add(barcode)
                if len(samples) < sample_count:
                    samples.append(
                        {
                            "barcode": barcode,
                            "title": str(record.get("title") or ""),
                            "artist": _primary_artist(record),
                            "date": str(record.get("date") or ""),
                            "country": str(record.get("country") or ""),
                            "status": str(record.get("status") or ""),
                        }
                    )
            elif len(invalid_examples) < 5:
                invalid_examples.append(barcode)
        if progress_every and total % progress_every == 0:
            elapsed = time.monotonic() - started
            print(
                f"[{elapsed:7.1f}s] {total:,} lines, "
                f"{with_barcode:,} with barcode ({with_barcode / total:.1%}), "
                f"{valid_gtin:,} valid GTIN",
                file=sys.stderr,
            )
        if limit and total >= limit:
            break
    return {
        "total": total,
        "bad_lines": bad_lines,
        "with_barcode": with_barcode,
        "valid_gtin": valid_gtin,
        "invalid_gtin": with_barcode - valid_gtin,
        "distinct_valid_barcodes": len(distinct),
        "hit_rate_with_barcode": round(with_barcode / total, 4) if total else 0.0,
        "hit_rate_valid_gtin": round(valid_gtin / total, 4) if total else 0.0,
        "barcode_lengths": dict(sorted(lengths.items(), key=lambda kv: int(kv[0]))),
        "invalid_examples": invalid_examples,
        "samples": samples,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure barcode coverage in a MusicBrainz JSON release dump."
    )
    parser.add_argument("dump", type=Path, help="release.tar.xz (or .jsonl[.xz|.gz])")
    parser.add_argument("--limit", type=int, default=0, help="stop after N lines (0 = whole dump)")
    parser.add_argument("--samples", type=int, default=5, help="sample rows to keep (default 5)")
    parser.add_argument(
        "--progress-every",
        type=int,
        default=200_000,
        help="stderr progress line every N lines (0 = silent)",
    )
    parser.add_argument("--output", type=Path, help="also write the JSON report here")
    args = parser.parse_args(argv)
    if not args.dump.exists():
        print(f"error: file not found: {args.dump}", file=sys.stderr)
        return 2
    try:
        with open_release_text(args.dump) as text:
            report = measure_release_stream(
                text,
                limit=args.limit,
                sample_count=args.samples,
                progress_every=args.progress_every,
            )
    except (OSError, EOFError, tarfile.TarError, lzma.LZMAError) as exc:
        print(f"error: cannot read {args.dump}: {exc}", file=sys.stderr)
        return 2
    report["dump"] = str(args.dump)
    payload = json.dumps(report, indent=2, ensure_ascii=False)
    print(payload)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
        print(f"report written to {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
