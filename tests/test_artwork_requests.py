from arc import artwork


def test_gui_dimensions_use_the_display_and_respect_android_limits():
    assert artwork.gui_dimensions("3840", "2160") == (3840, 2160)
    assert artwork.gui_dimensions("3840", "2160", 1080, android=True) == (1920, 1080)
    assert artwork.gui_dimensions("3840", "2160", 720, android=True) == (1280, 720)
    assert artwork.gui_dimensions("3840", "2160", 9999, android=True) == (3840, 2160)
    assert artwork.gui_dimensions("3840", "2160", android=True) == (1920, 1080)
    assert artwork.gui_dimensions("1920", "1080", android=True) == (1920, 1080)
    assert artwork.gui_dimensions("", "") == (1920, 1080)


def test_size_matches_the_card_and_preserves_artwork_version():
    source = "/api/v1/items/movie/images/primary?v=old"
    assert artwork.sized_url(source, artwork.POSTER, (1920, 1080)).endswith("?v=old&w=244&h=366")
    assert artwork.sized_url(source, artwork.POSTER, (3840, 2160)).endswith("?v=old&w=488&h=732")
    assert artwork.sized_url(source, artwork.THUMB, (1920, 1080)).endswith("?v=old&w=464&h=261")
    assert artwork.sized_url(source, (640, 0), (1920, 1080)).endswith("?v=old&w=640")
    assert artwork.sized_url(source + "&w=320", artwork.THUMB, (1920, 1080)) == source + "&w=320"
    assert artwork.sized_url("/api/items/title/theme", artwork.THUMB, (1920, 1080)) == "/api/items/title/theme"
    assert artwork.sized_url("https://some.example/poster.jpg", artwork.POSTER, (1920, 1080)) == "https://some.example/poster.jpg"


def test_artwork_warm_hint_matches_texture_dimensions():
    path = "/api/v1/items/movie/images/backdrop?v=original"
    gui = (3840, 2160)
    assert artwork.warm_hint("backdrop", gui) == "backdrop 1066 600"
    assert artwork.sized_url(path, artwork.BACKDROP, gui).endswith("&w=1066&h=600")
