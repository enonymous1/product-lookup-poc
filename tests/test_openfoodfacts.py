from __future__ import annotations

import io
import json
import urllib.error

import pytest

from product_lookup.sources import openfoodfacts


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _fake_urlopen(payload: dict):
    def _open(request: object, timeout: float = 10.0) -> _FakeResponse:
        return _FakeResponse(payload)

    return _open


def test_fetch_raw_hit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        openfoodfacts.urllib.request,
        "urlopen",
        _fake_urlopen({"status": 1, "product": {"product_name": "Nutella", "brands": "Ferrero"}}),
    )
    product, degraded = openfoodfacts.fetch_raw("3017620422003")
    assert product is not None and product["product_name"] == "Nutella"
    assert degraded is False
    assert openfoodfacts.lookup("3017620422003") is not None


def test_fetch_raw_miss_and_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(openfoodfacts.urllib.request, "urlopen", _fake_urlopen({"status": 0}))
    product, degraded = openfoodfacts.fetch_raw("0000000000000")
    assert product is None and degraded is False

    def _raise_urlerror(request: object, timeout: float = 10.0) -> None:
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(openfoodfacts.urllib.request, "urlopen", _raise_urlerror)
    product, degraded = openfoodfacts.fetch_raw("3017620422003")
    assert product is None and degraded is False


def test_fetch_raw_429_is_degraded(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise_429(request: object, timeout: float = 10.0) -> None:
        raise urllib.error.HTTPError(
            "https://example.com", 429, "Too Many Requests", {}, io.BytesIO()
        )

    monkeypatch.setattr(openfoodfacts.urllib.request, "urlopen", _raise_429)
    product, degraded = openfoodfacts.fetch_raw("3017620422003")
    assert product is None and degraded is True
