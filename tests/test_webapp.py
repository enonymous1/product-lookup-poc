from __future__ import annotations

import csv
from pathlib import Path

import pytest

from product_lookup.schema import Product
from product_lookup.store import count_products, open_db, upsert
from product_lookup.web.app import WebConfig, create_app


@pytest.fixture()
def client(tmp_path: Path):
    data_dir = tmp_path / "data"
    conn = open_db(data_dir / "products.db")
    upsert(
        conn,
        Product(
            barcode="3017620422003",
            barcode_normalized="3017620422003",
            name="Nutella",
            brand="Ferrero",
            source="openfoodfacts",
        ),
    )
    conn.close()
    app = create_app(WebConfig(data_dir=data_dir, offline=True))
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client, data_dir


def test_home_lists_recent_and_searches_db(client) -> None:
    test_client, _ = client
    resp = test_client.get("/")
    assert resp.status_code == 200
    assert b"Nutella" in resp.data
    resp = test_client.get("/", query_string={"q": "3017620422003"})
    assert resp.status_code == 200
    assert b"Nutella" in resp.data
    assert b"Ferrero" in resp.data


def test_home_miss_shows_miss_not_error(client) -> None:
    test_client, _ = client
    resp = test_client.get("/", query_string={"q": "0000000000000"})
    assert resp.status_code == 200
    assert b"No record" in resp.data


def test_product_page_edit_and_delete(client) -> None:
    test_client, data_dir = client
    resp = test_client.get("/product/3017620422003")
    assert resp.status_code == 200
    assert b"Nutella" in resp.data
    # Edit: brand changes, identity (barcode/GTIN/source) does not.
    resp = test_client.post(
        "/product/3017620422003/edit",
        data={
            "name": "Nutella",
            "brand": "Ferrero Rocher",
            "category": "Spreads",
            "description": "",
        },
    )
    assert resp.status_code == 302
    resp = test_client.get("/product/3017620422003")
    assert b"Ferrero Rocher" in resp.data
    assert b"Spreads" in resp.data
    # Delete: gone from the list and the count.
    resp = test_client.post("/product/3017620422003/delete")
    assert resp.status_code == 302
    conn = open_db(data_dir / "products.db")
    try:
        assert count_products(conn) == 0
    finally:
        conn.close()
    assert test_client.get("/product/3017620422003").status_code == 404


def test_products_filter_and_pagination(client) -> None:
    test_client, _ = client
    resp = test_client.get("/products", query_string={"q": "nutella"})
    assert resp.status_code == 200
    assert b"Nutella" in resp.data
    resp = test_client.get("/products", query_string={"q": "nothing-matches"})
    assert b"No products" in resp.data
    resp = test_client.get("/products", query_string={"page": "99"})
    assert resp.status_code == 200


def test_ingest_via_form(tmp_path: Path, client) -> None:
    test_client, data_dir = client
    dump = tmp_path / "tiny.csv"
    with dump.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["code", "product_name", "brands"])
        writer.writerow(["049000050103", "Coca-Cola", "Coca-Cola"])
    resp = test_client.post(
        "/ingest", data={"dump_file": str(dump), "url": "", "delete_source_after": ""}
    )
    assert resp.status_code == 200
    assert b"Ingested" in resp.data
    assert b"1 seen, 1 kept" in resp.data
    # And the row actually landed in the database.
    resp = test_client.get("/product/049000050103")
    assert resp.status_code == 200
    assert b"Coca-Cola" in resp.data
    resp = test_client.post("/ingest", data={"dump_file": str(tmp_path / "missing.csv")})
    assert b"File not found" in resp.data


def test_manifest_page_and_api(client) -> None:
    test_client, _ = client
    assert test_client.get("/manifest").status_code == 200
    resp = test_client.get("/api/lookup/3017620422003")
    assert resp.status_code == 200
    assert resp.get_json()["name"] == "Nutella"
    assert test_client.get("/api/lookup/0000000000000").status_code == 404
    resp = test_client.get("/api/products")
    assert resp.status_code == 200
    assert [row["name"] for row in resp.get_json()] == ["Nutella"]


def test_cross_site_post_rejected_same_origin_post_allowed(client) -> None:
    test_client, _ = client
    # A POST with a foreign Origin is a cross-site form submit: 403.
    resp = test_client.post(
        "/product/3017620422003/delete", headers={"Origin": "https://evil.example"}
    )
    assert resp.status_code == 403
    # Same-origin POSTs go through (test client sends no Host header
    # match issue: Origin naming the test host is accepted).
    resp = test_client.post("/product/3017620422003/delete", headers={"Origin": "http://localhost"})
    assert resp.status_code == 302
    # No Origin at all (curl, non-browser clients) is allowed — there
    # is nothing to compare — so this is a same-origin check, not auth.
    # (Proven by every other POST test in this file, which sends none.)


def test_serve_refuses_non_loopback_host() -> None:
    import argparse

    from product_lookup.cli import cmd_serve

    # noqa: S104 — the 0.0.0.0 here is test input asserting the refusal, not a bind.
    args = argparse.Namespace(host="0.0.0.0", port=5000, data_dir="data")  # noqa: S104
    assert cmd_serve(args) == 2
