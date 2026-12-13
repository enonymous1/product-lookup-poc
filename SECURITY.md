# Security policy

product-lookup-poc is a local-use proof of concept: a stdlib-only
Python CLI plus a localhost-only Flask UI. It publishes no registry
and runs no public service; the GitHub Pages site is a static story
page plus a seed-data snapshot of the UI.

## Supported versions

Only the latest release on `main` is supported. There are no
backported fixes.

## Reporting a vulnerability

Please report privately through GitHub's private vulnerability
reporting for this repository (Security tab → "Report a
vulnerability"), not in a public issue. Include the version or
commit, what you did, and what happened.

Areas that matter most here:

- The localhost web UI (`product-lookup serve`) — it reads and
  writes `products.db`, refuses non-loopback hosts, and checks
  same-origin on POSTs; a way around any of that is a report.
- Dump ingestion (`ingest`, local dump readers) — malformed or
  hostile dump files should fail loudly, not execute or write
  outside the data directory.
- The frozen Pages snapshot — it must contain seed data only,
  never a live database.

Out of scope: data accuracy of upstream dumps (Open Food Facts,
Open Products Facts, USDA), and the accuracy of the research
dossier's figures, which the site attributes rather than asserts.
