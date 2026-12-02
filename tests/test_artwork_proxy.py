import logging
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib import error, request

import pytest


@pytest.fixture
def proxy_type(monkeypatch):
    monkeypatch.setitem(sys.modules, "kodi.log", SimpleNamespace(log=logging.getLogger("test")))
    # A clean module so the surrounding suite can keep its own Kodi mocks.
    monkeypatch.delitem(sys.modules, "kodi.artwork", raising=False)
    from importlib import import_module
    return import_module("kodi.artwork").ArtworkProxy


@pytest.fixture
def upstream():
    seen = []

    class Images(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_HEAD(self):
            self.reply()

        def do_GET(self):
            self.reply()

        def reply(self):
            seen.append((self.command, self.path, self.headers.get("Authorization"),
                         self.headers.get("If-None-Match"), self.headers.get("If-Modified-Since")))
            if self.path.endswith("v=redirect"):
                self.send_response(302)
                self.send_header("Location", "/provider-image")
                self.end_headers()
                return
            unchanged = self.headers.get("If-None-Match") == '"art"'
            self.send_response(304 if unchanged else 200)
            self.send_header("ETag", '"art"')
            self.send_header("Last-Modified", "Wed, 02 Dec 2026 12:00:00 GMT")
            self.send_header("Cache-Control", "no-cache")
            if not unchanged:
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", "5")
            self.end_headers()
            if self.command == "GET" and not unchanged:
                self.wfile.write(b"image")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Images)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api = SimpleNamespace(base_url="http://127.0.0.1:%d" % server.server_port,
                          authorization={"Authorization": "Bearer scratch-token"})
    try:
        yield api, seen
    finally:
        server.shutdown()
        server.server_close()


def test_proxy_keeps_url_on_restart_but_scopes_profile_server_and_version(proxy_type, upstream, tmp_path):
    api, seen = upstream
    profile = ["one"]
    source = "/api/v1/items/title/images/primary?v=one&w=320"
    state = tmp_path / "artwork.json"

    first = proxy_type(api, lambda: profile[0], state)
    first.start()
    try:
        url = first.url_for(source)
        assert url and "scratch-token" not in url
        with request.urlopen(url) as res:
            assert res.read() == b"image"
    finally:
        first.stop()

    restarted = proxy_type(api, lambda: profile[0], state)
    restarted.start()
    try:
        assert restarted.url_for(source) == url
        assert restarted.url_for(source.replace("v=one", "v=two")) != url
        profile[0] = "two"
        assert restarted.url_for(source) != url
        with pytest.raises(error.HTTPError) as denied:
            request.urlopen(url)
        assert denied.value.code == 404
        profile[0] = "one"
        api.base_url += "/another-server"
        assert restarted.url_for(source) != url
        with pytest.raises(error.HTTPError) as denied:
            request.urlopen(url)
        assert denied.value.code == 404
        assert len(seen) == 1
    finally:
        restarted.stop()


def test_proxy_resolves_an_occupied_port_and_saves_the_replacement(proxy_type, upstream, tmp_path):
    api, _ = upstream
    state = tmp_path / "artwork.json"
    first = proxy_type(api, lambda: "one", state)
    first.start()
    second = proxy_type(api, lambda: "one", state)
    second.start()
    try:
        assert second.port and second.port != first.port
        assert proxy_type(api, lambda: "one", state).preferred_port == second.port
    finally:
        second.stop()
        first.stop()


def test_proxy_passes_artwork_validation_and_strips_auth_on_redirect(proxy_type, upstream):
    api, seen = upstream
    proxy = proxy_type(api, lambda: "one")
    proxy.start()
    try:
        url = proxy.url_for("/api/items/title/images/primary?local=one")
        with request.urlopen(request.Request(url, method="HEAD")) as res:
            modified = res.headers["Last-Modified"]
            assert res.headers["Content-Length"] == "5"
            assert res.headers["Cache-Control"] == "no-cache"
            assert res.read() == b""
        req = request.Request(url, headers={"If-None-Match": '"art"', "If-Modified-Since": modified})
        with pytest.raises(error.HTTPError) as unchanged:
            request.urlopen(req)
        assert unchanged.value.code == 304
        assert unchanged.value.headers["ETag"] == '"art"'
        assert seen[-1][3:] == ('"art"', modified)

        with request.urlopen(proxy.url_for("/api/items/title/images/primary?v=redirect")) as res:
            assert res.read() == b"image"
        assert seen[-2][2] == "Bearer scratch-token"
        assert seen[-1][1:3] == ("/provider-image", None)
    finally:
        proxy.stop()
