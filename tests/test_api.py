from arc.api import ArcAPI, APIError, Unreachable, normalise_address, versioned
from fake_server import FakeServer

import pytest
from urllib import error as urlerror


def make(routes, token="tok"):
    server = FakeServer(routes)
    api = ArcAPI("http://arc:8099", token=token, opener=server)
    return api, server


def test_normalise_address():
    assert normalise_address("192.168.1.20") == "http://192.168.1.20:8099"
    assert normalise_address("http://192.168.1.20") == "http://192.168.1.20:8099"
    assert normalise_address("https://arc.example.com") == "https://arc.example.com"
    assert normalise_address("192.168.1.20:9000") == "http://192.168.1.20:9000"
    assert normalise_address("arc.example.com/base") == "http://arc.example.com:8099/base"
    assert normalise_address("  ") is None
    assert normalise_address("has space") is None
    assert normalise_address("ftp://x") is None


def test_versioned():
    assert versioned("/api/items/x/stream") == "/api/v1/items/x/stream"
    assert versioned("/api/v1/items/x/stream") == "/api/v1/items/x/stream"
    assert versioned("https://cdn/x.jpg") == "https://cdn/x.jpg"


def test_get_sends_bearer_and_decodes():
    api, server = make({("GET", "identity"): (200, {"name": "Home Arc"})})
    assert api.identity() == {"name": "Home Arc"}
    assert server.requests[0]["auth"] == "Bearer tok"


def test_poll_link_states():
    api, _ = make({("GET", "auth/link/p"): (202, None)})
    assert api.poll_link("p") == ("waiting", None)
    api, _ = make({("GET", "auth/link/p"): (404, {"error": "gone"})})
    assert api.poll_link("p") == ("expired", None)
    api, _ = make({("GET", "auth/link/p"): (200, {"token": "T"})})
    assert api.poll_link("p") == ("approved", "T")


def test_next_episode_204_is_none():
    api, _ = make({("GET", "items/e1/next"): (204, None)})
    assert api.next_episode("e1") is None
    api, _ = make({("GET", "items/e1/next"): (200, {"id": "e2", "kind": "episode"})})
    assert api.next_episode("e1")["id"] == "e2"


def test_error_carries_needs_and_code():
    api, _ = make({("POST", "auth/profile"): (401, {"error": "PIN required", "needs": "pin", "code": "authentication_required"})})
    with pytest.raises(APIError) as e:
        api.choose_profile("p1")
    assert e.value.status == 401
    assert e.value.needs == "pin"
    assert e.value.code == "authentication_required"


def test_unreachable_wrapped():
    class Dead(object):
        def open(self, *a, **k):
            raise urlerror.URLError("down")

    api = ArcAPI("http://arc", token="t", opener=Dead())
    with pytest.raises(Unreachable):
        api.health()


def test_set_played_and_watchlist_bodies():
    api, server = make({("PUT", "items/i1/played"): (204, None),
                        ("PUT", "items/i1/watchlist"): (204, None)})
    api.set_played("i1", True)
    api.set_watchlist("i1", False)
    assert server.requests[0]["body"] == {"played": True}
    assert server.requests[1]["body"] == {"on": False}


def test_cast_link_returns_url():
    api, server = make({("POST", "cast"): (200, {"url": "http://arc/api/cast/T/api/items/i1/stream", "local_only": False})})
    assert api.cast_link("/api/items/i1/stream").endswith("/stream")
    assert server.requests[0]["body"] == {"url": "/api/items/i1/stream"}


def test_absolute_versions_api_paths():
    api, _ = make({})
    assert api.absolute("/api/items/i1/images/backdrop") == "http://arc:8099/api/v1/items/i1/images/backdrop"
    assert api.absolute("https://cdn/x.jpg") == "https://cdn/x.jpg"


def test_add_to_playlist_body_and_count():
    api, server = make({("POST", "playlists/p1/items"): (200, {"added": 1})})
    assert api.add_to_playlist("p1", ["m1"]) == 1
    assert server.requests[0]["body"] == {"item_ids": ["m1"]}


def test_missing_episodes_are_opt_in_and_authenticated():
    api, server = make({("GET", "series/show/seasons"): (200, {"seasons": []})})
    api.seasons("show")
    api.seasons("show", missing=True)
    assert [r["query"] for r in server.requests] == [{}, {"missing": "1"}]
    assert all(r["auth"] == "Bearer tok" for r in server.requests)


def test_artwork_warm_hint_is_optional_and_sent_with_browsing_requests():
    api, server = make({("GET", "home/continue"): (200, []),
                        ("GET", "items"): (200, {"items": []})})
    assert api.continue_watching(artwork_warm="thumb 464 261") == []
    assert api.items({"offset": "0"}, artwork_warm="poster 488 732") == {"items": []}
    api.items({"offset": "60"})
    header = "X-arc-artwork-warm"
    assert [r["headers"].get(header) for r in server.requests] == [
        "thumb 464 261", "poster 488 732", None,
    ]


@pytest.mark.parametrize(("header", "request_id"), [("42", "42"), ("unexpected-data", "-")])
def test_item_request_timing_uses_numeric_request_id(header, request_id):
    api, _ = make({("GET", "items"): (200, {"items": []}, {"X-Request-ID": header})})
    timings = {}
    assert api.items({"limit": 24}, timings=timings) == {"items": []}
    assert timings["request_id"] == request_id
    assert timings["bytes"] == len(b'{"items": []}')
    assert 0 < timings["sent_at_ms"] <= timings["received_at_ms"]
    assert all(timings[key] >= 0 for key in ("headers_ms", "body_ms", "json_ms"))


def test_asks_for_and_unpacks_compressed_answers():
    import gzip
    import json as _json
    from fake_server import FakeResponse

    class Gzipping(object):
        def __init__(self):
            self.headers = None

        def open(self, req, data=None, timeout=None):
            self.headers = dict(req.header_items())
            body = gzip.compress(_json.dumps({"name": "Arc"}).encode("utf-8"))
            return FakeResponse(200, body, {"Content-Encoding": "gzip"})

    opener = Gzipping()
    assert ArcAPI("http://arc", token="t", opener=opener).identity() == {"name": "Arc"}
    assert opener.headers.get("Accept-encoding") == "gzip"
