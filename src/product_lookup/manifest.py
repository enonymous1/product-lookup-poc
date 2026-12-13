"""Ingestion manifest: provenance for large source files you delete later.

The problem this solves: OPF dumps are multi-GB, USDA zips are
hundreds of MB. After ingestion you want the disk back, but you
still want to know — months later — *what* you ingested, *from
where*, *how big it was*, and *whether this exact file* is the one
already in the database.

So every ingestion is recorded twice, in two places with different
jobs:

- ``data/manifest.jsonl`` — append-only history. One line per
  ingestion, never rewritten, never deleted. Deleting the source
  file does not touch this file, so the history survives.
- ``products.db`` table ``ingested_sources`` — the same rows, keyed
  by SHA-256, so a re-ingest of the same file is a no-op instead of
  a duplicate, and so ``manifest`` can join provenance to products.

Recorded per source: kind (``opf_dump`` / ``off_jsonl`` / ``usda_zip`` / ``usda_csv``
/ ``goupc_bulk``), original filename + path as supplied, download
URL when you have one, size in bytes, SHA-256 of the file as
ingested, rows seen / rows kept (named rows that entered the index),
ingested_at, and status (``present`` / ``deleted``).

Source of truth, decided in v0.5.1: ``data/manifest.jsonl`` is the
append-only *history* — a line records the status at ingest time and
is never rewritten. ``products.db`` table ``ingested_sources`` is the
*current-status mirror*: ``manifest --verify`` (and the web UI's
``?verify=1``) re-checks the disk and writes the corrected status
into the DB only. The JSONL line stays as history; the DB says what
is true now.

Workflow: ``product-lookup ingest <file> [--url URL]`` records the
file and loads its named rows into ``products.db``. Then delete the
big file yourself (or ``--delete-source-after``) — the products stay
in SQLite, the manifest keeps the URL/size/checksum, and
``product-lookup manifest`` will show it as ``deleted`` with its
full history intact. Re-downloading the same URL later and running
``ingest`` again is detected by checksum and skipped.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from product_lookup.sources import local_dump

CHUNK = 1024 * 1024


@dataclass(frozen=True)
class IngestedSource:
    kind: str
    filename: str
    path: str
    url: str = ""
    size_bytes: int = 0
    sha256: str = ""
    rows_seen: int = 0
    rows_kept: int = 0
    ingested_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    status: str = "present"  # present | deleted

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "filename": self.filename,
            "path": self.path,
            "url": self.url,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "rows_seen": self.rows_seen,
            "rows_kept": self.rows_kept,
            "ingested_at": self.ingested_at,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> IngestedSource:
        return cls(
            kind=str(raw.get("kind", "")),
            filename=str(raw.get("filename", "")),
            path=str(raw.get("path", "")),
            url=str(raw.get("url", "")),
            size_bytes=int(str(raw.get("size_bytes", 0) or 0)),
            sha256=str(raw.get("sha256", "")),
            rows_seen=int(str(raw.get("rows_seen", 0) or 0)),
            rows_kept=int(str(raw.get("rows_kept", 0) or 0)),
            ingested_at=str(raw.get("ingested_at", "")),
            status=str(raw.get("status", "present")),
        )


def sha256_of(path: Path) -> str:
    """SHA-256 of a file, streamed in 1 MB chunks (dumps are GBs)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def human_size(size_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size_bytes < 1024 or unit == "TB":
            return f"{size_bytes:.1f} {unit}" if unit != "B" else f"{size_bytes} B"
        size_bytes //= 1024
    return f"{size_bytes} B"


def load_manifest(manifest_path: Path) -> list[IngestedSource]:
    """Read the append-only history; missing file = empty history."""
    if not manifest_path.exists():
        return []
    entries: list[IngestedSource] = []
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(IngestedSource.from_dict(json.loads(line)))
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    return entries


def append_manifest(manifest_path: Path, entry: IngestedSource) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")


def already_ingested(manifest_path: Path, sha256: str) -> IngestedSource | None:
    for entry in load_manifest(manifest_path):
        if entry.sha256 == sha256:
            return entry
    return None


def verify_manifest(manifest_path: Path, db_path: Path | None = None) -> list[IngestedSource]:
    """Re-check each entry's file: present on disk, or deleted since ingest.

    Returns updated entries (status corrected). The history file
    itself is *not* rewritten by verify — history is append-only.
    When ``db_path`` names an existing database, the corrected status
    is written into its ``ingested_sources`` mirror (the DB is the
    current-status view; the JSONL is the history). A missing DB is
    not created by a verify.
    """
    verified: list[IngestedSource] = []
    for entry in load_manifest(manifest_path):
        present = Path(entry.path).exists() if entry.path else False
        status = "present" if present else "deleted"
        verified.append(
            IngestedSource(**{**entry.to_dict(), "status": status})  # type: ignore[arg-type]
        )
    if db_path is not None and db_path.exists():
        from product_lookup.store import open_db

        conn = open_db(db_path)
        try:
            for entry in verified:
                conn.execute(
                    "UPDATE ingested_sources SET status = ? WHERE sha256 = ?",
                    (entry.status, entry.sha256),
                )
            conn.commit()
        finally:
            conn.close()
    return verified


def ingest_dump(
    dump_path: Path,
    *,
    data_dir: Path,
    url: str = "",
    delete_source_after: bool = False,
    progress: Callable[[int, int], None] | None = None,
    progress_every: int = 200_000,
) -> tuple[IngestedSource, bool]:
    """Ingest one dump: checksum it, load named rows, record provenance.

    Returns (entry, was_new). When the SHA-256 is already in the
    manifest the file is *not* re-loaded — it is the same file you
    already ingested, even under a different filename.

    ``progress(rows_seen, rows_kept)`` is called every
    ``progress_every`` rows so a multi-million-row ingest does not
    look frozen; the CLI prints it to stderr, keeping the final
    report on stdout clean.
    """
    from product_lookup.store import open_db, upsert

    manifest_path = data_dir / "manifest.jsonl"
    kind = local_dump.detect_format(dump_path)
    checksum = sha256_of(dump_path)
    existing = already_ingested(manifest_path, checksum)
    if existing is not None:
        return existing, False

    # One connection for the whole ingest, closed in a finally: the
    # old code opened one for the rows and a second for the
    # provenance row, and an exception mid-load leaked the first
    # while leaving a half-ingested DB with no manifest record.
    conn = open_db(data_dir / "products.db")
    try:
        rows_seen = 0
        rows_kept = 0
        for product in local_dump.iter_dump_products(dump_path):
            rows_seen += 1
            if progress is not None and rows_seen % progress_every == 0:
                progress(rows_seen, rows_kept)
            if not product.name:
                continue
            # Provenance: a JSONL product already carries its real OFF
            # product URL. A CSV/USDA row only has the local path, so a
            # user-supplied download --url replaces that (the path is
            # not a URL, and the manifest holds the full provenance).
            if url and not (product.source_url or "").startswith("http"):
                product = replace(product, source_url=url)
            if upsert(conn, product):
                rows_kept += 1

        entry = IngestedSource(
            kind=kind,
            filename=dump_path.name,
            path=str(dump_path),
            url=url,
            size_bytes=dump_path.stat().st_size,
            sha256=checksum,
            rows_seen=rows_seen,
            rows_kept=rows_kept,
            status="present",
        )
        # Mirror into SQLite so provenance travels with products.db.
        conn.execute(
            """
            INSERT OR REPLACE INTO ingested_sources
                (sha256, kind, filename, path, url, size_bytes,
                 rows_seen, rows_kept, ingested_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.sha256,
                entry.kind,
                entry.filename,
                entry.path,
                entry.url,
                entry.size_bytes,
                entry.rows_seen,
                entry.rows_kept,
                entry.ingested_at,
                entry.status,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    append_manifest(manifest_path, entry)

    if delete_source_after:
        dump_path.unlink()
    return entry, True
