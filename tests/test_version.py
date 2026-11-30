from __future__ import annotations

import json
from pathlib import Path

from product_lookup import __version__

ROOT = Path(__file__).resolve().parent.parent


def test_version_is_single_sourced() -> None:
    """The version lives in product_lookup.__version__ only.

    pyproject.toml reads it dynamically (no second spelling to drift),
    web/package.json and the static site footer must match it. This
    test is the guard that would have caught web staying at 0.3.0
    while Python moved to 0.5.0. Text checks, not tomllib, so the
    test runs on Python 3.10 as well as 3.11+.
    """
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'dynamic = ["version"]' in pyproject
    assert 'version = { attr = "product_lookup.__version__" }' in pyproject
    # No hard-coded version line anywhere in [project].
    project_section = pyproject.split("[project.optional-dependencies]")[0]
    assert "\nversion = " not in project_section
    web_package = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))
    assert web_package["version"] == __version__
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert f"product-lookup-poc v{__version__}" in index
