import threading
from http import server as httpserver
from urllib import error, request

import pytest

from arc.connections import KeepAliveOpener


@pytest.fixture
def upstream():
    seen = {"connections": set(), "close_next": False, "posts": []}

    class Handler(httpserver.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_POST(self):
            seen["posts"].append(self.client_address)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.close_connection = True

        def do_GET(self):
            seen["connections"].add(self.client_address)
            status = 404 if self.path == "/missing" else 200
            body = b"nope" if status == 404 else b"hello"
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            if seen["close_next"]:
                seen["close_next"] = False
                self.close_connection = True
            self.end_headers()
            self.wfile.write(body)

    srv = httpserver.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % srv.server_address[1], seen
    srv.shutdown()
    srv.server_close()


def test_reuses_one_connection(upstream):
    base, seen = upstream
    opener = KeepAliveOpener()
    for _ in range(5):
        with opener.open(request.Request(base + "/a"), timeout=5) as res:
            assert res.status == 200 and res.read() == b"hello"
    assert len(seen["connections"]) == 1


def test_errors_and_a_closed_idle_connection(upstream):
    base, seen = upstream
    opener = KeepAliveOpener()
    with pytest.raises(error.HTTPError) as missing:
        opener.open(request.Request(base + "/missing"), timeout=5)
    assert missing.value.code == 404 and missing.value.read() == b"nope"
    seen["close_next"] = True
    with opener.open(request.Request(base + "/a"), timeout=5) as res:
        assert res.read() == b"hello"
    with opener.open(request.Request(base + "/a"), timeout=5) as res:  # needs a new connection
        assert res.read() == b"hello"
    assert len(seen["connections"]) == 2

def test_write_uses_a_fresh_connection_and_is_not_retried(upstream):
    base, seen = upstream
    opener = KeepAliveOpener()
    with opener.open(request.Request(base + "/a"), timeout=5) as res:
        assert res.read() == b"hello"
    with pytest.raises(error.URLError):
        opener.open(request.Request(base + "/write", data=b"body"), timeout=5)
    assert len(seen["posts"]) == 1
    assert seen["posts"][0] not in seen["connections"]
    opener.close()
