# Reuse connections to Arc

## What changed

The API client and the artwork proxy now keep a few idle connections to the server open and reuse them (`resources/lib/arc/connections.py`). Before this, Python's urllib sent `Connection: close` on every request. Each API call and each image therefore opened a new TCP connection, and over HTTPS that meant a new TLS handshake too. A Home screen loads 30–60 images and a Library page loads 24–60.

The artwork proxy also answers Kodi over HTTP/1.1, so Kodi keeps its loopback connection open between images.

## Why

This is the largest remaining loading cost that the speed PRs (#78–#82) don't touch. It matters most for HTTPS and remote addresses, and on low-powered boxes where handshakes cost real processor time. Plex for Kodi gets the same behaviour from a `requests` session.

## Decisions

- Up to 8 idle connections per server. Each is dropped after 20 seconds idle.
- A GET or HEAD on a reused connection that the server has already closed is retried once on a
  fresh connection. Writes use a fresh connection without automatic retries, since the server
  may have applied the write before the response was interrupted.
- Redirects behave as before:
  - API calls follow redirects only on the same host.
  - Artwork redirects are followed without Arc's credentials, through urllib.
  - Theme music doesn't follow redirects.
- When the environment sets an HTTP proxy, or for anything other than `http`/`https`, requests still go through urllib.
- Long-lived event streams go through the same opener. Their connections are closed rather than reused when the stream ends.
- A proxied image with no `Content-Length` closes the loopback connection, so Kodi knows the body has ended.

## Checks

- `python3 -m pytest -q`: 225 passed, 1 skipped. Two new tests check that five requests share one connection, and that an error answer and a server-closed idle connection are handled.
- `python3 tools/check.py`: all good.
- Not run in Kodi or on real hardware, and not timed.

## Logging

Nothing new. Failures are logged where they were before, with the route name only.
