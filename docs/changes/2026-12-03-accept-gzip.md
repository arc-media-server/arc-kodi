# Ask Arc for compressed answers

## What changed

API requests now send `Accept-Encoding: gzip`, and the client unzips answers that Arc compressed (`resources/lib/arc/api.py`). Lists of titles, Home rows and search results arrive several times smaller. This needs arc-media-server's compression PR. Older servers send uncompressed answers, which are read as before.

## Why

This mostly helps away from home and over Wi‑Fi, where a Library page's download time is noticeable. Plex for Kodi asks for compression on every request.

## Decisions

- Only API calls ask for compression. Artwork is already compressed, and event streams are never compressed.
- An answer that claims gzip but won't unzip is treated as an unexpected answer and logged once with its route.

## Checks

- `python3 -m pytest -q`: 226 passed, 1 skipped. A new test checks the header and the unzipping.
- `python3 tools/check.py`: all good.
- Not run in Kodi or against a real server.

## Logging

One warning, naming the route, when a compressed answer can't be unzipped.
