"""product-lookup-poc: barcode in, schematized product record out.

Private, offline-first proof of concept. See README.md for the
source priority order and the rules each source must follow.
"""

from __future__ import annotations

__version__ = "0.5.0"

#: One User-Agent for every live client, built from the version so it
#: cannot go stale again (four copies still said 0.1.0 at v0.4.0).
#: Clients that need more context append to it, never re-spell it.
USER_AGENT = f"product-lookup-poc/{__version__} (private offline proof of concept)"
