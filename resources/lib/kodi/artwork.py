"""A tiny local HTTP proxy (127.0.0.1 only) so Kodi's image loader can fetch Arc's artwork, which
needs the Bearer header Kodi's <texture> can't send. It forwards GET and HEAD to Arc and
streams the response. Kodi receives a stable loopback URL scoped to the server and profile,
with no session token in it.
"""

import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
from http import server as httpserver
from urllib import error as urlerror
from urllib import parse, request

from arc.connections import KeepAliveOpener
from arc.thememusic import is_theme_path
from .log import log

# Routes that serve an image. The proxy refuses anything else, so a stray request can't reach the
# rest of the API with the token attached.
_IMAGE_PARTS = ("/images/", "/artwork", "/image", "/trickplay/", "/preroll")


def _is_image_path(path):
    return any(part in path for part in _IMAGE_PARTS)


# Theme music never follows a redirect with the profile's Authorization header.
class _NoThemeRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ArtworkProxy(object):
    def __init__(self, api, profile_id, state_path=None):
        self.api = api
        self.profile_id = profile_id
        self.state_path = Path(state_path) if state_path else None
        self.preferred_port, self._key = self._load_state()
        self._server = None
        self._thread = None
        self.port = 0
        self._bifs = {}                 # (scope, item, file) -> BIF, the last two
        self._bif_lock = threading.Lock()
        # Reused connections to Arc: a screen of artwork no longer opens one per image.
        self._artwork = KeepAliveOpener("drop_auth")
        self._theme = KeepAliveOpener("none", fallback=request.build_opener(_NoThemeRedirect()))

    def _load_state(self):
        if self.state_path is not None:
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                port = data["port"]
                key = bytes.fromhex(data["key"])
                if type(port) is int and 1024 <= port <= 65535 and len(key) == 32:
                    return port, key
            except (OSError, ValueError, TypeError, KeyError):
                pass
        return 0, secrets.token_bytes(32)

    def _save_state(self):
        if self.state_path is None or self.port == self.preferred_port:
            return
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.state_path.parent,
                                             prefix="artwork-", delete=False) as tmp:
                tmp_path = tmp.name
                json.dump({"port": self.port, "key": self._key.hex()}, tmp)
            os.replace(tmp_path, self.state_path)
            self.preferred_port = self.port
        except OSError as e:
            log.debug("artwork cache address not saved (%s)", type(e).__name__)
        finally:
            if tmp_path is not None and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def _scope(self, base_url):
        profile = self.profile_id()
        if not profile or not base_url:
            return ""
        return hmac.new(self._key, (base_url + "\0" + str(profile)).encode("utf-8"), hashlib.sha256).hexdigest()

    def _url(self, path):
        scope = self._scope(self.api.base_url)
        return "http://127.0.0.1:%d/a/%s%s" % (self.port, scope, path) if scope else ""

    def start(self):
        if self._server is not None:
            return self.port
        api = self.api
        proxy = self

        class Handler(httpserver.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # Kodi keeps its loopback connection too

            def log_message(self, *a):
                pass

            def do_GET(self):
                self.serve()

            def do_HEAD(self):
                self.serve()

            def artwork_headers(self, headers):
                for name in ("Content-Type", "Content-Length", "Cache-Control", "ETag", "Last-Modified"):
                    value = headers.get(name)
                    if value is not None:
                        self.send_header(name, value)

            def serve(self):
                # A previous profile's URLs can still be pending in Kodi's image loader.
                base_url = api.base_url
                scope = proxy._scope(base_url)
                prefix = "/a/" + scope
                auth = api.authorization
                if not scope or not auth or not self.path.startswith(prefix + "/"):
                    self.send_error(404)
                    return
                path = self.path[len(prefix):]
                parts = path.split("?", 1)[0]
                decoded = parse.unquote(parts)
                if "\\" in decoded or any(p in (".", "..") for p in decoded.split("/")):
                    self.send_error(404)
                    return
                if path.startswith("/bif/") and self.command == "GET":
                    proxy._serve_bif_frame(self, scope, path)
                    return
                theme = is_theme_path("/api/v1" + path)
                if not theme and not _is_image_path(parts):
                    self.send_error(404)
                    return
                req = request.Request(base_url + "/api/v1" + path, method=self.command)
                for k, v in auth.items():
                    # Only Arc gets the token, even if it redirects an image to its provider.
                    req.add_unredirected_header(k, v)
                if not theme:
                    for name in ("If-None-Match", "If-Modified-Since"):
                        value = self.headers.get(name)
                        if value is not None:
                            req.add_header(name, value)
                try:
                    opener = proxy._theme if theme else proxy._artwork
                    with opener.open(req, timeout=20) as resp:
                        self.send_response(resp.status)
                        self.artwork_headers(resp.headers)
                        if resp.headers.get("Content-Length") is None:
                            self.close_connection = True  # no length: the end of the body is the close
                            self.send_header("Connection", "close")
                        self.end_headers()
                        if self.command == "GET":
                            while True:
                                chunk = resp.read(65536)
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                except urlerror.HTTPError as e:
                    with e:
                        if e.code == 304:
                            self.send_response(304)
                            self.artwork_headers(e.headers)
                            self.end_headers()
                        else:
                            self.send_error(e.code)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # Kodi dropped an image request when the view changed.
                except Exception as e:
                    log.debug("artwork fetch failed (%s)", type(e).__name__)
                    try:
                        self.send_error(502)
                    except OSError:
                        pass

        try:
            self._server = httpserver.ThreadingHTTPServer(("127.0.0.1", self.preferred_port), Handler)
        except OSError:
            if not self.preferred_port:
                raise
            self._server = httpserver.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._save_state()
        self._thread = threading.Thread(target=self._server.serve_forever, name="arc-artwork", daemon=True)
        self._thread.start()
        log.info("artwork proxy on 127.0.0.1:%d", self.port)
        return self.port

    # MARK: - timeline thumbnails

    def bif_url(self, item_id, file_id, index):
        """A local URL for frame `index` of a file's timeline thumbnails."""
        return self._url("/bif/%s/%s/%d.jpg" % (parse.quote(str(item_id), safe=""),
                                               parse.quote(str(file_id), safe=""), int(index)))

    def _bif(self, scope, item_id, file_id):
        """The file's BIF, fetched once and kept (the last two files)."""
        from arc.bif import BIF
        key = (scope, item_id, file_id)
        with self._bif_lock:
            if key in self._bifs:
                return self._bifs[key]
        data = self.api.bif(item_id, file_id)
        bif = BIF(data) if data else None
        with self._bif_lock:
            self._bifs[key] = bif
            while len(self._bifs) > 2:
                self._bifs.pop(next(iter(self._bifs)))
        if bif is not None:
            log.debug("timeline thumbnails: %d frames", len(bif))
        return bif

    def _serve_bif_frame(self, handler, scope, path):
        try:
            _, _, item_id, file_id, name = path.split("?", 1)[0].split("/", 4)
            frame = None
            bif = self._bif(scope, parse.unquote(item_id), parse.unquote(file_id))
            if bif is not None:
                frame = bif.frame(int(name.split(".", 1)[0]))
            if not frame:
                handler.send_error(404)
                return
            handler.send_response(200)
            handler.send_header("Content-Type", "image/jpeg")
            handler.send_header("Content-Length", str(len(frame)))
            handler.end_headers()
            handler.wfile.write(frame)
        except Exception as e:
            log.debug("timeline thumbnail failed (%s)", type(e).__name__)
            try:
                handler.send_error(502)
            except Exception:
                pass

    def url_for(self, api_path):
        """A Kodi-loadable local URL for an Arc image path (/api/... or /api/v1/...)."""
        if not api_path:
            return ""
        if api_path.startswith("http://") or api_path.startswith("https://"):
            return api_path  # already absolute (rare: remote artwork redirects)
        path = api_path
        if path.startswith("/api/v1/"):
            path = path[len("/api/v1"):]
        elif path.startswith("/api/"):
            path = path[len("/api"):]
        elif not path.startswith("/"):
            path = "/" + path
        return self._url(path)

    def stop(self):
        """Stops the server and its thread. Kodi waits for every thread an add-on started before
        it lets the add-on end (and kills it after 5 s at Kodi's exit), so this must run."""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        self._artwork.close()
        self._theme.close()
