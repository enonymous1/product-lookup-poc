"""Tests for scripts/measure_musicbrainz.py (loaded as a module, not installed)."""

from __future__ import annotations

import gzip
import importlib.util
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "measure_musicbrainz.py"


def _load_script() -> object:
    spec = importlib.util.spec_from_file_location("measure_musicbrainz", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "barcode": "3017620422003",
        "title": "Nutella Sessions",
        "artist-credit": [{"name": "Spiderbait", "artist": {"name": "Spiderbait"}}],
        "date": "2004-03-29",
        "country": "AU",
        "status": "Official",
    }
    record.update(overrides)
    return record


def _write_tar_xz(path: Path, records: list[dict[str, object] | str]) -> None:
    lines = "".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in records)
    data = lines.encode("utf-8")
    with tarfile.open(path, "w:xz") as archive:
        for name, payload in [
            ("TIMESTAMP", b"20261128-001001\n"),
            ("mbdump/release", data),
        ]:
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))


@pytest.fixture(scope="module")
def script() -> object:
    return _load_script()


def test_tar_xz_counts_and_samples(tmp_path: Path, script: object) -> None:
    dump = tmp_path / "release.tar.xz"
    _write_tar_xz(
        dump,
        [
            _record(),  # valid GTIN, artist-credit name
            _record(barcode=None, title="No Barcode"),
            _record(barcode="", title="Empty Barcode"),
            _record(barcode="3017620422004", title="Bad Check Digit"),
            _record(barcode="3017620422003", title="Same Barcode Again"),
            _record(
                barcode="049000050103",
                title="Nested Artist Only",
                **{"artist-credit": [{"artist": {"name": "Stadio"}}]},
            ),
            "{not json",
        ],
    )
    with script.open_release_text(dump) as text:  # type: ignore[attr-defined]
        report = script.measure_release_stream(text, progress_every=0)  # type: ignore[attr-defined]
    assert report["total"] == 7
    assert report["bad_lines"] == 1
    assert report["with_barcode"] == 4
    assert report["valid_gtin"] == 3
    assert report["invalid_gtin"] == 1
    assert report["invalid_examples"] == ["3017620422004"]
    # Same barcode on two releases counts once as distinct.
    assert report["distinct_valid_barcodes"] == 2
    assert report["barcode_lengths"] == {"12": 1, "13": 3}
    assert report["hit_rate_valid_gtin"] == round(3 / 7, 4)
    assert [s["title"] for s in report["samples"]] == [
        "Nutella Sessions",
        "Same Barcode Again",
        "Nested Artist Only",
    ]
    assert report["samples"][2]["artist"] == "Stadio"


def test_limit_stops_early(tmp_path: Path, script: object) -> None:
    dump = tmp_path / "sample.jsonl"
    dump.write_text(
        "".join(json.dumps(_record(barcode="3017620422003")) + "\n" for _ in range(10)),
        encoding="utf-8",
    )
    with script.open_release_text(dump) as text:  # type: ignore[attr-defined]
        report = script.measure_release_stream(text, limit=3, progress_every=0)  # type: ignore[attr-defined]
    assert report["total"] == 3


def test_gz_single_file(tmp_path: Path, script: object) -> None:
    dump = tmp_path / "sample.jsonl.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as handle:
        handle.write(json.dumps(_record()) + "\n")
    with script.open_release_text(dump) as text:  # type: ignore[attr-defined]
        report = script.measure_release_stream(text, progress_every=0)  # type: ignore[attr-defined]
    assert (report["total"], report["valid_gtin"]) == (1, 1)


def test_tarball_without_release_member_raises(tmp_path: Path, script: object) -> None:
    dump = tmp_path / "empty.tar.xz"
    with tarfile.open(dump, "w:xz") as archive:
        payload = b"nothing here\n"
        info = tarfile.TarInfo("TIMESTAMP")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    with pytest.raises(ValueError, match="no release JSONL member"):
        script.open_release_text(dump)  # type: ignore[attr-defined]


def test_cli_reports_json_and_missing_file(tmp_path: Path) -> None:
    dump = tmp_path / "release.tar.xz"
    _write_tar_xz(dump, [_record()])
    result = subprocess.run(  # noqa: S603 - sys.executable + tmp fixture paths only
        [sys.executable, str(SCRIPT), str(dump), "--limit", "1", "--progress-every", "0"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert (report["total"], report["valid_gtin"]) == (1, 1)
    assert report["dump"] == str(dump)
    missing = subprocess.run(  # noqa: S603 - sys.executable + tmp fixture paths only
        [sys.executable, str(SCRIPT), str(tmp_path / "nope.tar.xz")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing.returncode == 2
    assert "file not found" in missing.stderr
