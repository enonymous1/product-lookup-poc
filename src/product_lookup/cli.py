"""CLI: ``lookup`` / ``backfill`` / ``measure`` / ``ingest`` / ``manifest`` / ``gs1``.

All paths are ``pathlib.Path``; CSVs are opened with ``newline=""``
and written with ``lineterminator="\\n"`` so Windows text mode does
not double carriage returns (cross-platform CI lesson).
"""

from __future__ import annotations

import argparse
import csv
import json
import socket
import sys
import time
from pathlib import Path

from product_lookup import __version__, gs1
from product_lookup.manifest import (
    human_size,
    ingest_dump,
    load_manifest,
    verify_manifest,
)
from product_lookup.measure import measure, read_codes
from product_lookup.pipeline import lookup
from product_lookup.store import append_jsonl, download_image, open_db, upsert


def _data_dir(args: argparse.Namespace) -> Path:
    return Path(args.data_dir)


def _dump_files(args: argparse.Namespace) -> list[Path]:
    return [Path(p) for p in (args.dump or [])]


def _db_path(args: argparse.Namespace) -> Path | None:
    db = _data_dir(args) / "products.db"
    return db if db.exists() else None


def cmd_lookup(args: argparse.Namespace) -> int:
    product, degraded = lookup(
        args.barcode,
        dump_files=_dump_files(args),
        use_openfoodfacts=not args.no_api,
        web_urls=args.url or None,
        db_path=_db_path(args),
    )
    if product is None:
        print(f"miss: {args.barcode} (degraded={degraded})")
        return 1
    if args.download_image:
        product = download_image(product, _data_dir(args) / "images")
    if args.save:
        # Closed in a finally: an open SQLite connection holds a
        # lock on products.db (on Windows, that blocks the next
        # command from even opening it).
        conn = open_db(_data_dir(args) / "products.db")
        try:
            upsert(conn, product)
        finally:
            conn.close()
        append_jsonl(_data_dir(args) / "products.jsonl", product)
    if args.jsonld:
        print(json.dumps(product.to_jsonld(), indent=2, ensure_ascii=False))
    else:
        print(json.dumps(product.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_backfill(args: argparse.Namespace) -> int:
    codes = read_codes(Path(args.input), column=args.column)
    data_dir = _data_dir(args)
    conn = open_db(data_dir / "products.db")
    try:
        jsonl_path = data_dir / "products.jsonl"
        found = 0
        degraded_count = 0
        started = time.monotonic()
        for index, code in enumerate(codes, start=1):
            if index % 100 == 0:
                elapsed = time.monotonic() - started
                print(
                    f"backfill: {index:,}/{len(codes):,} codes, "
                    f"{found:,} found ({elapsed:.0f}s elapsed)",
                    file=sys.stderr,
                )
            product, degraded = lookup(
                code,
                dump_files=_dump_files(args),
                use_openfoodfacts=not args.no_api,
                db_path=_db_path(args),
            )
            if degraded:
                degraded_count += 1
            if product is None:
                continue
            found += 1
            if args.download_images:
                product = download_image(product, data_dir / "images")
            upsert(conn, product)
            append_jsonl(jsonl_path, product)
    finally:
        conn.close()
    print(
        f"backfill: {found}/{len(codes)} found, "
        f"{degraded_count} degraded, wrote {jsonl_path} + products.db"
    )
    return 0


def cmd_measure(args: argparse.Namespace) -> int:
    codes = read_codes(Path(args.input), column=args.column)
    report = measure(
        codes,
        dump_files=_dump_files(args),
        use_openfoodfacts=not args.no_api,
        db_path=_db_path(args),
        limit=args.limit,
    )
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["total", "found", "hit_rate", "degraded"])
            writer.writerow(
                [report.total, report.found, round(report.hit_rate, 4), report.degraded]
            )
            writer.writerow(["source", "hits"])
            for source, hits in sorted(report.by_source.items()):
                writer.writerow([source, hits])
    print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    if report.degraded:
        print("WARNING: run was degraded (throttled) — hit rate is not a measurement.")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    dump = Path(args.dump_file)
    if not dump.exists():
        print(f"ingest: file not found: {dump}")
        return 2
    started = time.monotonic()
    print(
        f"ingest: {dump.name} — checksumming, then loading rows (progress every 200,000 rows)…",
        file=sys.stderr,
    )

    def report_progress(rows_seen: int, rows_kept: int) -> None:
        elapsed = time.monotonic() - started
        print(
            f"ingest: {rows_seen:,} rows seen, {rows_kept:,} kept ({elapsed:.0f}s elapsed)",
            file=sys.stderr,
        )

    entry, was_new = ingest_dump(
        dump,
        data_dir=_data_dir(args),
        url=args.url or "",
        delete_source_after=args.delete_source_after,
        progress=report_progress,
    )
    if not was_new:
        print(
            f"already ingested: {entry.filename} "
            f"({human_size(entry.size_bytes)}, sha256 {entry.sha256[:12]}…, "
            f"{entry.rows_kept} rows kept on {entry.ingested_at}) — skipped, nothing re-loaded."
        )
        return 0
    print(
        f"ingested: {entry.filename}\n"
        f"  kind: {entry.kind}\n"
        f"  url: {entry.url or '(none given — pass --url so you can re-download it later)'}\n"
        f"  size: {human_size(entry.size_bytes)} ({entry.size_bytes} bytes)\n"
        f"  sha256: {entry.sha256}\n"
        f"  rows: {entry.rows_seen} seen, {entry.rows_kept} kept\n"
        f"  recorded in data/manifest.jsonl + products.db (ingested_sources)"
    )
    if args.delete_source_after:
        print("  source file deleted as requested — products stay in products.db.")
    else:
        print("  safe to delete the source file now; run `product-lookup manifest` to check.")
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    manifest_path = _data_dir(args) / "manifest.jsonl"
    entries = (
        verify_manifest(manifest_path, _data_dir(args) / "products.db")
        if args.verify
        else load_manifest(manifest_path)
    )
    if not entries:
        print(f"no ingestions recorded yet ({manifest_path} does not exist or is empty)")
        return 0
    total_bytes = sum(e.size_bytes for e in entries)
    deleted_bytes = sum(e.size_bytes for e in entries if e.status == "deleted")
    present_bytes = total_bytes - deleted_bytes
    for entry in entries:
        print(
            f"{entry.ingested_at[:10]}  {entry.status:8}  {human_size(entry.size_bytes):>9}  "
            f"{entry.rows_kept:>6} rows kept  {entry.filename}\n"
            f"             sha256 {entry.sha256[:16]}…  url: {entry.url or '(none)'}"
        )
    print(
        f"\ntotal ingested: {human_size(total_bytes)} across {len(entries)} file(s); "
        f"{human_size(present_bytes)} still on disk, "
        f"{human_size(deleted_bytes)} already reclaimed by deleting sources."
    )
    return 0


def cmd_gs1(args: argparse.Namespace) -> int:
    value = args.value.strip()
    if value.startswith(("http://", "https://")):
        try:
            link = gs1.parse_digital_link(value)
        except ValueError as exc:
            print(f"invalid Digital Link: {exc}")
            return 2
        print(
            json.dumps(
                {
                    "domain": link.domain,
                    "gtin14": link.gtin14,
                    "batch_lot": link.batch_lot,
                    "serial": link.serial,
                    "expiry": link.expiry,
                    "expiry_iso": link.expiry_iso,
                    "link_type": link.link_type,
                    "extra_ais": link.extra_ais,
                },
                indent=2,
            )
        )
        return 0
    canonical = gs1.to_gtin14(value)
    if not canonical:
        print(f"not a valid GTIN: {value}")
        return 2
    result: dict[str, object] = {
        "barcode": value,
        "gtin14": canonical,
        "gtin_format": gs1.gtin_format(value) or "UPC-A (check digit reconstructed)",
    }
    if args.domain:
        result["digital_link_uri"] = gs1.build_digital_link(args.domain, canonical)
    print(json.dumps(result, indent=2))
    return 0


def find_available_port(host: str, start: int, attempts: int = 10) -> int | None:
    """First free TCP port at or above ``start`` (probe-bind upward).

    The configured port is a preference, not a demand (standing
    rule): never fail startup on a taken port, and never kill
    whatever holds it. Returns None when every probed port is busy.
    """
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    for port in range(start, start + attempts):
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return port
    return None


def cmd_serve(args: argparse.Namespace) -> int:
    """Start the local web UI (Flask, localhost only by default)."""
    try:
        from product_lookup.web.app import WebConfig, create_app
    except ImportError:
        print('Error: the web UI needs Flask — pip install -e ".[web]" in this venv')
        return 2
    host = args.host
    if host not in ("127.0.0.1", "localhost", "::1"):
        print(
            f"Refusing to bind {host}: this app reads and writes your products.db, "
            "so it only serves on loopback. Use --host 127.0.0.1 (the default)."
        )
        return 2
    port = find_available_port(host, args.port)
    if port is None:
        print(
            f"No free port in {args.port}–{args.port + 9} on {host}. Pass --port with a free port."
        )
        return 2
    if port != args.port:
        print(f"Port {args.port} is in use — using {port} instead.")
    app = create_app(WebConfig(data_dir=_data_dir(args), host=host, port=port))
    print(f"Serving product-lookup on http://{host}:{port}/ (local only, Ctrl+C to stop)")
    app.run(host=host, port=port, use_reloader=False, threaded=True)
    return 0


def cmd_freeze(args: argparse.Namespace) -> int:
    """Freeze the seed dataset to a static site for GitHub Pages."""
    try:
        from product_lookup.web.freeze import freeze_seed
    except ImportError:
        print('Error: freeze needs Flask — pip install -e ".[web]" in this venv')
        return 2
    out = Path(args.out)
    seed_file = Path(args.seed_file) if args.seed_file else None
    if seed_file is not None and not seed_file.exists():
        print(f"freeze: seed file not found: {seed_file}")
        return 2
    result = freeze_seed(out, seed_file=seed_file)
    print(
        f"froze {result['products']} seed products to {result['out']} "
        f"({len(result['files'])} files)"
    )
    print(
        "Sample data only — the live database was not read. "
        "Serve it locally or publish it to GitHub Pages."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="product-lookup",
        description="Barcode in, schematized product record out (local, offline-first).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--data-dir", default="data", help="output dir (default: data)")
    parser.add_argument(
        "--dump",
        action="append",
        default=[],
        help="local dump file (OFF/OPF CSV[.gz] or USDA zip); repeatable, first wins",
    )
    parser.add_argument("--no-api", action="store_true", help="skip the OpenFoodFacts API")
    sub = parser.add_subparsers(dest="command", required=True)

    p_lookup = sub.add_parser("lookup", help="look one barcode up")
    p_lookup.add_argument("barcode")
    p_lookup.add_argument(
        "--url", action="append", default=[], help="explicit page URL to try (generic web)"
    )
    p_lookup.add_argument(
        "--save", action="store_true", help="save to products.db + products.jsonl"
    )
    p_lookup.add_argument("--download-image", action="store_true")
    p_lookup.add_argument("--no-api", action="store_true", help="skip the OpenFoodFacts API")
    p_lookup.add_argument(
        "--jsonld",
        action="store_true",
        help="print Schema.org + GS1 JSON-LD instead of the flat record",
    )
    p_lookup.set_defaults(func=cmd_lookup)

    p_backfill = sub.add_parser("backfill", help="look up every barcode in a CSV")
    p_backfill.add_argument("input", help="CSV with a barcode column")
    p_backfill.add_argument("--column", default="barcode")
    p_backfill.add_argument("--download-images", action="store_true")
    p_backfill.add_argument("--no-api", action="store_true", help="skip the OpenFoodFacts API")
    p_backfill.set_defaults(func=cmd_backfill)

    p_measure = sub.add_parser("measure", help="hit rate per source on a sample")
    p_measure.add_argument("input", help="CSV with a barcode column")
    p_measure.add_argument("--column", default="barcode")
    p_measure.add_argument("--limit", type=int, default=100)
    p_measure.add_argument("--output", help="optional CSV report path")
    p_measure.add_argument("--no-api", action="store_true", help="skip the OpenFoodFacts API")
    p_measure.set_defaults(func=cmd_measure)

    p_ingest = sub.add_parser(
        "ingest",
        help="ingest a dump file: checksum + load into products.db + record in manifest",
    )
    p_ingest.add_argument("dump_file", help="OFF/OPF CSV[.gz], OFF JSONL[.gz], or USDA zip")
    p_ingest.add_argument("--url", default="", help="download URL, for re-downloading later")
    p_ingest.add_argument(
        "--delete-source-after",
        action="store_true",
        help="delete the source file after a successful ingest",
    )
    p_ingest.set_defaults(func=cmd_ingest)

    p_manifest = sub.add_parser("manifest", help="list ingested sources and their history")
    p_manifest.add_argument(
        "--verify",
        action="store_true",
        help="re-check which source files still exist on disk",
    )
    p_manifest.set_defaults(func=cmd_manifest)

    p_gs1 = sub.add_parser(
        "gs1", help="GTIN-14 + Digital Link for a barcode, or parse a Digital Link URI"
    )
    p_gs1.add_argument("value", help="barcode, or a https://…/01/<gtin> Digital Link URI")
    p_gs1.add_argument("--domain", default="", help="resolver domain to build a Digital Link with")
    p_gs1.set_defaults(func=cmd_gs1)

    p_serve = sub.add_parser("serve", help="start the local web UI (localhost only)")
    p_serve.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    p_serve.add_argument(
        "--port",
        type=int,
        default=5000,
        help="preferred port; probes upward if taken (default: 5000)",
    )
    p_serve.set_defaults(func=cmd_serve)

    p_freeze = sub.add_parser(
        "freeze", help="render the web UI to a static site (seed data only) for GitHub Pages"
    )
    p_freeze.add_argument("--out", default="site", help="output directory (default: site)")
    p_freeze.add_argument(
        "--seed-file",
        default="",
        help="seed JSON to freeze (default: sample/seed_products.json)",
    )
    p_freeze.set_defaults(func=cmd_freeze)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
