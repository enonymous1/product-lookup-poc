"""Guards for the static site's hand-written HTML/CSS/assets.

These pin two layout bugs that screenshot review caught after the
fact: the duplicate ``id="timeline"`` (v0.6.3 — ``renderTimeline``
targeted the section and wiped its heading) and the frozen-app
screenshot stretching vertically (v0.6.4 — CSS constrained the width
but nothing set ``height: auto``, so the ``height`` attribute's
1400px survived at a 560px display width).
"""

from __future__ import annotations

import re
import struct
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def test_index_html_has_no_duplicate_ids() -> None:
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'id="([^"]+)"', index)
    duplicates = [name for name, count in Counter(ids).items() if count > 1]
    assert duplicates == [], f"duplicate id attributes: {duplicates}"


def test_app_shot_image_keeps_its_aspect_ratio() -> None:
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    match = re.search(
        r'<img\s+src="assets/flask-ui\.png(?:\?[^"]*)?"[^>]*'
        r'width="(\d+)"\s+height="(\d+)"',
        index,
    )
    assert match is not None, "frozen-app <img> not found in web/index.html"
    declared = (int(match.group(1)), int(match.group(2)))

    web_copy = ROOT / "web" / "public" / "assets" / "flask-ui.png"
    docs_copy = ROOT / "docs" / "assets" / "flask-ui.png"
    assert _png_size(web_copy) == declared
    assert docs_copy.read_bytes() == web_copy.read_bytes()

    css = (ROOT / "web" / "src" / "style.css").read_text(encoding="utf-8")
    rule = re.search(r"\.app-shot img \{([^}]*)\}", css)
    assert rule is not None, ".app-shot img rule not found"
    assert "height: auto" in rule.group(1)
