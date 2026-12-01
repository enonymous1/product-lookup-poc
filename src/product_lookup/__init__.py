"""product-lookup-poc: barcode in, schematized product record out.

Offline-first proof of concept that runs locally: the repository is
public, the tool itself is not a service and publishes no registry.
See README.md for the source priority order and the rules each
source must follow.

Version single source of truth (v0.5.3): ``__version__`` here is the
Python version — ``pyproject.toml`` reads it dynamically, and
``web/package.json`` + the static site footer must match it (pinned
by ``tests/test_version.py``).
"""

from __future__ import annotations

__version__ = "0.5.3"

#: One User-Agent for every live client, built from the version so it
#: cannot go stale again (four copies still said 0.1.0 at v0.4.0).
#: Clients that need more context append to it, never re-spell it.
USER_AGENT = f"product-lookup-poc/{__version__} (local offline proof of concept)"
