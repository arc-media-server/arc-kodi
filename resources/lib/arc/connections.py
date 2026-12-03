"""Reused connections to Arc.

urllib closes the connection after every request (it sends "Connection: close"), so each API
call and each image the artwork proxy fetches paid for a new TCP connection and, over HTTPS, a
new TLS handshake. KeepAliveOpener has the same `open(request, data, timeout)` shape as a urllib
opener but keeps a few idle connections per server and reuses them.

Plain Python (no Kodi imports).
"""

import http.client
import io
import ssl
import threading
import time
from urllib import error as urlerror
from urllib import parse, request

IDLE_SECONDS = 20       # drop idle connections before a server or proxy is likely to
MAX_IDLE = 8            # per server: Kodi loads a handful of images at once
_RETRYABLE = (http.client.RemoteDisconnected, http.client.BadStatusLine,
              ConnectionResetError, BrokenPipeError, ConnectionAbortedError)

_context = None


def _tls():
    global _context
    if _context is None:
        _context = ssl.create_default_context()
    return _context


class _Response(object):
    """An http.client response that hands its connection back when it's read and closed."""

    def __init__(self, opener, key, conn, resp, url):
        self._opener, self._key, self._conn, self._resp = opener, key, conn, resp
        self.status = resp.status
        self.reason = resp.reason
        self.headers = resp.headers
        self.url = url

    def read(self, amt=None):
        return self._resp.read(amt)

    def readline(self, limit=-1):
        return self._resp.readline(limit)

    def __iter__(self):
        return iter(self._resp)

    def getcode(self):
        return self.status

    def close(self):
        conn, self._conn = self._conn, None
        if conn is None:
            return
        reusable = self._resp.isclosed() and not self._resp.will_close
        self._resp.close()
        if reusable:
            self._opener._release(self._key, conn)
        else:
            conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


class KeepAliveOpener(object):
    """`redirects`: "same_host" follows redirects only within the server (the API: the token
    never leaves it); "drop_auth" follows them anywhere but without the unredirected headers, as
    urllib does (artwork Arc sends on to its provider); "none" follows none (theme music)."""

    def __init__(self, redirects="same_host", fallback=None):
        self.redirects = redirects
        self._idle = {}
        self._lock = threading.Lock()
        self._fallback = fallback

    # MARK: - the pool

    def _take(self, key):
        now = time.monotonic()
        with self._lock:
            idle = self._idle.get(key) or []
            while idle:
                conn, since = idle.pop()
                if now - since < IDLE_SECONDS and conn.sock is not None:
                    return conn
                conn.close()
        return None

    def _release(self, key, conn):
        with self._lock:
            idle = self._idle.setdefault(key, [])
            if len(idle) < MAX_IDLE:
                idle.append((conn, time.monotonic()))
                return
        conn.close()

    def close(self):
        with self._lock:
            pools, self._idle = self._idle, {}
        for idle in pools.values():
            for conn, _ in idle:
                conn.close()

    @staticmethod
    def _connect(key, timeout):
        scheme, host, port = key
        if scheme == "https":
            return http.client.HTTPSConnection(host, port, timeout=timeout, context=_tls())
        return http.client.HTTPConnection(host, port, timeout=timeout)

    # MARK: - requests

    def open(self, req, data=None, timeout=20):
        if isinstance(req, str):
            req = request.Request(req)
        if data is not None:
            req.data = data
        url = req.full_url
        parts = parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or _proxied(parts):
            return self._urllib(req, timeout)
        method = req.get_method()
        headers = dict(req.header_items())
        for hop in range(6):
            status, resp = self._send(parts, method, req.data, headers, timeout, url)
            location = resp.headers.get("Location") if status in (301, 302, 303, 307, 308) else None
            if not location or self.redirects == "none" or hop == 5:
                break
            target = parse.urlsplit(parse.urljoin(url, location))
            if target.scheme not in ("http", "https"):
                break
            same = (target.scheme, target.netloc) == (parts.scheme, parts.netloc)
            if not same and self.redirects != "drop_auth":
                break
            resp.close()
            if self.redirects == "drop_auth":
                # Arc's credentials never follow a redirect: ask once, with urllib, without them.
                again = request.Request(target.geturl(), headers=dict(req.headers), method="GET")
                return self._urllib(again, timeout)
            url, parts = target.geturl(), target
            if status != 307 and status != 308:
                method, req.data = ("GET" if method != "HEAD" else "HEAD"), None
        if 200 <= status < 300:
            return resp
        body = b""
        try:
            body = resp.read() if method != "HEAD" else b""
        finally:
            resp.close()
        raise urlerror.HTTPError(url, status, resp.reason, resp.headers, io.BytesIO(body))

    def _send(self, parts, method, body, headers, timeout, url):
        port = parts.port or (443 if parts.scheme == "https" else 80)
        key = (parts.scheme, parts.hostname, port)
        target = parts.path or "/"
        if parts.query:
            target += "?" + parts.query
        headers = {k: v for k, v in headers.items() if k.lower() not in ("connection", "host")}
        if parts.netloc:
            headers["Host"] = parts.netloc
        # A dropped response does not tell us whether Arc applied a write.
        # Use a fresh connection for writes so a stale pooled socket cannot lose one.
        can_retry = method in ("GET", "HEAD")
        for attempt in (0, 1):
            conn = self._take(key) if can_retry and attempt == 0 else None
            reused = conn is not None
            if conn is None:
                conn = self._connect(key, timeout)
            elif conn.sock is not None:
                conn.sock.settimeout(timeout)
            conn.timeout = timeout
            try:
                conn.request(method, target, body=body, headers=headers)
                resp = conn.getresponse()
            except _RETRYABLE as e:
                conn.close()
                if reused:
                    continue  # the server had closed the idle connection: try a new one
                raise urlerror.URLError(e)
            except OSError:
                conn.close()
                raise  # timeouts, refusals, TLS failures: callers handle these as urllib's
            except http.client.HTTPException as e:
                conn.close()
                raise urlerror.URLError(e)
            if method == "HEAD":
                resp.read()
            return resp.status, _Response(self, key, conn, resp, url)
        raise urlerror.URLError("connection closed")

    def _urllib(self, req, timeout):
        opener = self._fallback or request.build_opener()
        return opener.open(req, timeout=timeout)


def _proxied(parts):
    """True when the environment sends this host through an HTTP proxy: leave that to urllib."""
    proxies = request.getproxies()
    if parts.scheme not in proxies:
        return False
    try:
        return not request.proxy_bypass(parts.hostname or "")
    except Exception:
        return True
