"""Live web UI (Flask) + static freeze for product-lookup-poc.

Flask lives in the ``web`` extra (``pip install -e ".[web]"``) so the
core stays stdlib-only. See ``web/app.py`` (live UI) and
``web/freeze.py`` (static snapshot for GitHub Pages).
"""
