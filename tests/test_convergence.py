"""Guards for the v0.7.0 convergence batch (docs/review-2026-12-13.md).

These pin the checklist items that silently rot: action majors and
runtimes, Dependabot ecosystems, the theme picker contract shared by
both surfaces, themed scrollbars, serve's next-available-port probe,
ingest progress, and the screenshot set + manifest.
"""

from __future__ import annotations

import json
import socket
import struct
from pathlib import Path

from product_lookup.cli import find_available_port
from product_lookup.manifest import ingest_dump

ROOT = Path(__file__).resolve().parent.parent


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_workflows_use_current_actions_and_runtimes() -> None:
    ci = _read(".github/workflows/ci.yml")
    web = _read(".github/workflows/web.yml")
    for workflow in (ci, web):
        assert "actions/checkout@v7" in workflow
        assert "node-version: 22" in workflow
        assert "node-version: 20" not in workflow
    assert "actions/setup-python@v7" in ci
    assert "actions/setup-node@v7" in ci
    assert '"3.13"' in ci
    assert "permissions:" in ci
    assert "actions/configure-pages@v6" in web
    assert "actions/upload-pages-artifact@v5" in web
    assert "actions/deploy-pages@v5" in web
    # Pages stays validate -> build -> deploy, never one job.
    for job in ("validate:", "build:", "deploy:"):
        assert job in web


def test_dependabot_covers_all_ecosystems_grouped_monthly() -> None:
    dependabot = _read(".github/dependabot.yml")
    for ecosystem in ("github-actions", "pip", "npm"):
        assert f"package-ecosystem: {ecosystem}" in dependabot
    assert dependabot.count("interval: monthly") == 3
    assert dependabot.count("groups:") == 3
    assert 'directory: "/web"' in dependabot


def test_workflows_doc_and_security_policy_exist() -> None:
    workflows_doc = _read("docs/workflows.md")
    for action in (
        "actions/checkout",
        "actions/setup-python",
        "actions/setup-node",
        "actions/configure-pages",
        "actions/upload-pages-artifact",
        "actions/deploy-pages",
    ):
        assert action in workflows_doc
    security = _read("SECURITY.md")
    assert "private vulnerability" in security.lower()


def test_theme_picker_contract_on_both_surfaces() -> None:
    story = _read("web/index.html")
    base = _read("src/product_lookup/web/templates/base.html")
    for html in (story, base):
        assert "data-theme-picker" in html
        assert 'role="menuitemradio"' in html
        for mode in ("light", "dark", "auto"):
            assert f'data-theme-option="{mode}"' in html
        # Pre-paint script, shared storage key, stored value is the mode.
        assert "product-lookup-theme-mode" in html
        assert "data-theme-mode" in html
        assert "favicon.svg" in html
    assert "product-lookup-theme-mode" in _read("web/src/main.ts")
    assert "product-lookup-theme-mode" in _read("src/product_lookup/web/static/theme.js")
    assert (ROOT / "web" / "public" / "favicon.svg").exists()
    assert (ROOT / "src" / "product_lookup" / "web" / "static" / "favicon.svg").exists()
    # Flask base also gets the skip link the story site already had.
    assert 'class="skip-link" href="#main"' in base
    assert '<main id="main">' in base


def test_themed_scrollbars_on_both_surfaces() -> None:
    for css in (
        _read("web/src/style.css"),
        _read("src/product_lookup/web/static/style.css"),
    ):
        assert "--scrollbar-thumb" in css
        assert "scrollbar-width: thin" in css
        assert "::-webkit-scrollbar-thumb" in css
        assert "scrollbar-gutter: stable" in css
        assert ":focus-visible" in css
        assert 'html[data-theme="dark"]' in css
        assert 'html[data-theme="light"]' in css


def test_find_available_port_probes_upward() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        assert find_available_port("127.0.0.1", port, attempts=1) is None
        found = find_available_port("127.0.0.1", port, attempts=10)
        assert found is not None and port < found <= port + 9


def test_ingest_reports_progress(tmp_path: Path) -> None:
    dump = tmp_path / "dump.csv"
    rows = ["code,product_name,brands"]
    rows += [f"30176204220{i:02d},Product {i},Brand" for i in range(10)]
    dump.write_text("\n".join(rows) + "\n", encoding="utf-8")
    calls: list[tuple[int, int]] = []
    entry, was_new = ingest_dump(
        dump,
        data_dir=tmp_path / "data",
        progress=lambda seen, kept: calls.append((seen, kept)),
        progress_every=3,
    )
    assert was_new
    assert entry.rows_seen == 10
    assert calls == [(3, 2), (6, 5), (9, 8)]


def test_screenshot_set_and_manifest() -> None:
    manifest = json.loads(_read("screenshots/manifest.json"))
    shots = manifest["shots"]
    files = {shot["file"] for shot in shots}
    assert files == {
        "desktop-dark.png",
        "desktop-light.png",
        "mobile-dark.png",
        "mobile-light.png",
        "app-desktop-dark.png",
        "app-desktop-light.png",
        "app-mobile-dark.png",
        "app-mobile-light.png",
    }
    for shot in shots:
        path = ROOT / "screenshots" / shot["file"]
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
        width, height = struct.unpack(">II", data[16:24])
        assert (width, height) == (shot["width"], shot["height"])
        assert shot["theme"] in ("dark", "light")
