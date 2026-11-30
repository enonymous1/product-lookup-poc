from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pytest

from product_lookup import cli
from product_lookup.measure import MeasureReport
from product_lookup.schema import Product

NUTELLA = Product(
    barcode="3017620422003",
    barcode_normalized="3017620422003",
    name="Nutella",
    brand="Ferrero",
    source="openfoodfacts",
)


def _codes_csv(path: Path, codes: list[str]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["barcode"])
        for code in codes:
            writer.writerow([code])
    return path


def _ns(**kwargs: object) -> argparse.Namespace:
    base = {
        "data_dir": "data",
        "dump": [],
        "no_api": True,
        "url": [],
        "save": False,
        "download_image": False,
        "download_images": False,
        "jsonld": False,
        "column": "barcode",
        "limit": 100,
        "output": None,
        "domain": "",
        "delete_source_after": False,
        "verify": False,
    }
    base.update(kwargs)
    return argparse.Namespace(**base)


def test_cmd_gs1_barcode_and_link_and_invalid(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.cmd_gs1(_ns(value="3017620422003", domain="id.brand.com")) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["gtin14"] == "03017620422003"
    assert out["digital_link_uri"] == "https://id.brand.com/01/03017620422003"
    assert cli.cmd_gs1(_ns(value="https://id.brand.com/01/03017620422003/10/LOT42?17=271231")) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["batch_lot"] == "LOT42" and out["expiry_iso"] == "2027-12-31"
    assert cli.cmd_gs1(_ns(value="not-a-code")) == 2
    assert cli.cmd_gs1(_ns(value="https://id.brand.com/01/03017620422004")) == 2


def test_cmd_lookup_hit_miss_save_and_jsonld(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "lookup", lambda *a, **k: (NUTELLA, False))
    args = _ns(barcode="3017620422003", data_dir=str(tmp_path / "data"))
    assert cli.cmd_lookup(args) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "Nutella"
    # --save writes products.db + products.jsonl; --jsonld prints JSON-LD.
    args = _ns(barcode="3017620422003", data_dir=str(tmp_path / "data"), save=True, jsonld=True)
    assert cli.cmd_lookup(args) == 0
    assert (tmp_path / "data" / "products.db").exists()
    assert (tmp_path / "data" / "products.jsonl").exists()
    assert "@context" in capsys.readouterr().out
    monkeypatch.setattr(cli, "lookup", lambda *a, **k: (None, False))
    assert cli.cmd_lookup(_ns(barcode="0000000000000")) == 1
    assert "miss" in capsys.readouterr().out


def test_cmd_backfill_and_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    codes = _codes_csv(tmp_path / "codes.csv", ["3017620422003", "0000000000000"])

    def _fake_lookup(code: str, **kwargs: object) -> tuple[Product | None, bool]:
        return (NUTELLA, False) if code == "3017620422003" else (None, False)

    monkeypatch.setattr(cli, "lookup", _fake_lookup)
    args = _ns(input=str(codes), data_dir=str(tmp_path / "data"))
    assert cli.cmd_backfill(args) == 0
    assert "1/2 found" in capsys.readouterr().out
    assert (tmp_path / "data" / "products.db").exists()
    assert cli.cmd_manifest(_ns(data_dir=str(tmp_path / "data"))) == 0
    assert "no ingestions" in capsys.readouterr().out


def test_cmd_measure_writes_csv_and_warns_when_degraded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    codes = _codes_csv(tmp_path / "codes.csv", ["3017620422003"])
    report = MeasureReport(total=1, found=1, degraded=1)
    report.by_source["openfoodfacts"] = 1
    monkeypatch.setattr(cli, "measure", lambda *a, **k: report)
    out_csv = tmp_path / "measure.csv"
    args = _ns(input=str(codes), output=str(out_csv))
    assert cli.cmd_measure(args) == 0
    assert "WARNING" in capsys.readouterr().out
    assert out_csv.exists()
    assert "openfoodfacts,1" in out_csv.read_text(encoding="utf-8")


def test_cmd_ingest_new_and_already_ingested(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dump = tmp_path / "products.csv"
    with dump.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["code", "product_name", "brands"])
        writer.writerow(["3017620422003", "Nutella", "Ferrero"])
    args = _ns(dump_file=str(dump), data_dir=str(tmp_path / "data"), url="")
    assert cli.cmd_ingest(args) == 0
    assert "ingested:" in capsys.readouterr().out
    assert cli.cmd_ingest(args) == 0  # same SHA-256: no-op, not a duplicate
    assert "already ingested" in capsys.readouterr().out
    assert cli.cmd_ingest(_ns(dump_file=str(tmp_path / "missing.csv"))) == 2
