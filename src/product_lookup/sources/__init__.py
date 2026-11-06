"""Pluggable sources. Each one yields ``Product`` records in the one schema.

Priority order (README.md): local dumps first, free APIs second,
generic web extraction third, paid bulk last. A source returns
``None`` on a miss — it never invents a name, price, or image.
"""

from __future__ import annotations
