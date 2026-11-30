from __future__ import annotations

import csv
from pathlib import Path

from product_lookup.manifest import (
    already_ingested,
    human_size,
    ingest_dump,
    load_manifest,
    sha256_of,
    verify_manifest,
)


def _write_dump(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["code", "product_name", "brands"])
        writer.writerow(["049000050103", "Coca-Cola", "Coca-Cola"])
        writer.writerow(["3017620422003", "Nutella", "Ferrero"])


def test_ingest_records_url_size_checksum_and_rows(tmp_path: Path) -> None:
    dump = tmp_path / "en.openproductsfacts.org.products.csv"
    _write_dump(dump)
    data_dir = tmp_path / "data"
    entry, was_new = ingest_dump(dump, data_dir=data_dir, url="https://example.com/products.csv")
    assert was_new is True
    assert entry.url == "https://example.com/products.csv"
    assert entry.size_bytes == dump.stat().st_size
    assert entry.sha256 == sha256_of(dump)
    assert entry.rows_seen == 2
    assert entry.rows_kept == 2
    # History survives as a plain JSONL line.
    assert len(load_manifest(data_dir / "manifest.jsonl")) == 1


def test_reingest_same_file_is_noop(tmp_path: Path) -> None:
    dump = tmp_path / "products.csv"
    _write_dump(dump)
    data_dir = tmp_path / "data"
    entry1, new1 = ingest_dump(dump, data_dir=data_dir)
    entry2, new2 = ingest_dump(dump, data_dir=data_dir)
    assert new1 is True and new2 is False
    assert entry1.sha256 == entry2.sha256
    assert len(load_manifest(data_dir / "manifest.jsonl")) == 1
    assert already_ingested(data_dir / "manifest.jsonl", entry1.sha256) is not None


def test_history_survives_source_deletion(tmp_path: Path) -> None:
    dump = tmp_path / "products.csv"
    _write_dump(dump)
    data_dir = tmp_path / "data"
    entry, _ = ingest_dump(dump, data_dir=data_dir, url="https://example.com/products.csv")
    dump.unlink()  # the space-saving step: delete the big file
    # Manifest history is intact, with URL + checksum to re-download.
    entries = load_manifest(data_dir / "manifest.jsonl")
    assert len(entries) == 1
    assert entries[0].sha256 == entry.sha256
    assert entries[0].url == "https://example.com/products.csv"
    # Verify reports it as deleted, not as gone from history.
    verified = verify_manifest(data_dir / "manifest.jsonl")
    assert verified[0].status == "deleted"
    # And the products are still in SQLite without the source file.
    from product_lookup.pipeline import lookup

    product, _ = lookup("049000050103", use_openfoodfacts=False, db_path=data_dir / "products.db")
    assert product is not None
    assert product.name == "Coca-Cola"


def test_verify_updates_db_mirror_not_the_history_file(tmp_path: Path) -> None:
    # v0.5.1 decision: manifest.jsonl is append-only history, the DB
    # ingested_sources table is the current-status mirror. Verify
    # writes the corrected status into the DB only.
    import sqlite3

    dump = tmp_path / "products.csv"
    _write_dump(dump)
    data_dir = tmp_path / "data"
    entry, _ = ingest_dump(dump, data_dir=data_dir)
    dump.unlink()
    db_path = data_dir / "products.db"
    verified = verify_manifest(data_dir / "manifest.jsonl", db_path)
    assert verified[0].status == "deleted"
    # History file untouched: its line still says present (status at
    # ingest time); the DB now says deleted (status now).
    assert load_manifest(data_dir / "manifest.jsonl")[0].status == "present"
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT status FROM ingested_sources WHERE sha256 = ?", (entry.sha256,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None and row[0] == "deleted"


def test_human_size() -> None:
    assert human_size(500) == "500 B"
    assert human_size(2048) == "2.0 KB"
    assert human_size(3 * 1024 * 1024) == "3.0 MB"
