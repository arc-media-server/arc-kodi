import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from arc import home as rows


@pytest.fixture
def windows(monkeypatch):
    class TabsMixin:
        pass

    class ArcWindow:
        def __init__(self, session):
            self.session = session

    for name, module in {
        "xbmc": SimpleNamespace(),
        "xbmcgui": SimpleNamespace(),
        "kodi.compat": SimpleNamespace(T=lambda n: str(n), episode_heading=Mock(), episode_code=Mock()),
        "kodi.log": SimpleNamespace(log=Mock()),
        "kodi.windows.base": SimpleNamespace(ArcWindow=ArcWindow, list_item=Mock(),
                                             ACTION_CONTEXT=(), ACTION_PLAY=()),
        "kodi.windows.library": SimpleNamespace(TabsMixin=TabsMixin, TAB_BASE=121, TABS=120),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    loaded = {}
    for name in ("cards", "home", "recommended"):
        path = Path(__file__).parents[1] / "resources/lib/kodi/windows" / (name + ".py")
        spec = importlib.util.spec_from_file_location("kodi.windows." + name, path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        loaded[name] = module
    return SimpleNamespace(**loaded)


@pytest.mark.parametrize(("style", "images"), [
    (rows.POSTER, ["poster"]),
    (rows.THUMB, ["backdrop"]),
    (rows.BACKDROP, ["backdrop", "logo"]),
])
def test_shelf_prepares_the_artwork_its_layout_uses(windows, style, images):
    session = SimpleNamespace(prefs={}, art=Mock(return_value="kodi-url"))
    card = rows.card({"id": "m1", "kind": "movie", "title": "Test",
                      "images": {"primary": "poster", "backdrop": "backdrop", "logo": "logo"}})
    windows.cards.card_list_item(session, card, style, shelf=True)
    assert [call.args[0] for call in session.art.call_args_list] == images


def test_recommended_refresh_only_binds_changed_rows(windows):
    window = windows.recommended.RecommendedWindow(session=SimpleNamespace(prefs={}), library={"id": 1})
    window.set_label = Mock()
    window._clear_slot = Mock()
    window._layout_rows = Mock()

    def bind(index, cards, error):
        window.rows[index]["cards"] = cards

    window._fill_row = Mock(side_effect=bind)
    row = {"id": "top", "style": rows.POSTER, "title": (None, "Top"), "cards": [{"id": 1}]}
    window._show([row])
    window._fill_row.assert_called_once()
    window._fill_row.reset_mock()
    window._layout_rows.reset_mock()
    window._clear_slot.reset_mock()

    window._show([row])
    window._fill_row.assert_not_called()
    window._layout_rows.assert_not_called()
    window._clear_slot.assert_not_called()

    window._show([dict(row, cards=[{"id": 2}])])
    window._fill_row.assert_called_once_with(0, [{"id": 2}], None)


def test_light_library_card_keeps_rewatch_progress(windows):
    session = SimpleNamespace(prefs={}, art=Mock(return_value="kodi-url"))
    item = {"id": "m1", "kind": "movie", "title": "Test", "runtime_min": 100,
            "user_data": {"played": True, "position_ms": 1200000},
            "images": {"primary": "poster", "backdrop": "backdrop", "logo": "logo"}}
    li = windows.cards.grid_list_item(session, item, rows.POSTER)
    assert [call.args[0] for call in session.art.call_args_list] == ["poster"]
    props = windows.cards.list_item.call_args.kwargs["props"]
    assert props == {"watched": "true", "unwatched": "", "progress": "20"}
    li.getVideoInfoTag.return_value.setResumePoint.assert_called_once_with(1200.0, 6000.0)


def test_home_fetches_second_batch_before_the_last_card_without_rebinding(windows):
    film = lambda i: {"id": str(i), "title": str(i), "kind": "movie"}
    api = Mock()
    api.items.side_effect = [
        {"items": [film(i) for i in range(12)], "total": 40},
        {"items": [film(i) for i in range(12, 24)], "total": 40},
    ]
    window = windows.home.HomeWindow(SimpleNamespace(api=api, prefs={}))
    row = {"source": ("recent", {"id": 1, "kind": "movies"}), "style": rows.POSTER}
    window.rows = [row]
    window._fill_row = lambda idx, cards, error: row.update(cards=cards)
    control = Mock()
    window.list_control = Mock(return_value=control)
    window._shelf_item = Mock(side_effect=lambda row, card: card)
    window._focus_memory = Mock()
    window.run_async = lambda work, done: done(work(), None)
    cards, more = window._initial_page(row, 12)
    window._loaded_row(0, 0, cards, more, None)

    control.getSelectedPosition.return_value = 6
    window._extend_row(0)
    assert api.items.call_count == 1
    control.getSelectedPosition.return_value = 7
    window._extend_row(0)

    assert [(call.args[0]["offset"], call.args[0]["limit"]) for call in api.items.call_args_list] == [
        ("0", "12"), ("12", "12"),
    ]
    assert [card["id"] for card in row["cards"]] == [str(i) for i in range(24)]
    control.reset.assert_not_called()
    control.selectItem.assert_called_once_with(7)


def test_cached_tail_keeps_repeated_playlist_entries(windows):
    window = windows.home.HomeWindow(SimpleNamespace(prefs={}))
    row = {"source": ("playlist", "fixture"), "style": rows.POSTER}
    window.rows = [row]
    window._fill_row = lambda idx, cards, error: row.update(cards=cards)
    control = Mock()
    control.getSelectedPosition.return_value = 7
    window.list_control = Mock(return_value=control)
    window._shelf_item = Mock(side_effect=lambda row, card: card)
    window._focus_memory = Mock()
    cards = [{"id": str(i)} for i in range(12)] + [{"id": "0"}]
    window._loaded_row(0, 0, cards, False, None)
    assert row["cards"] == cards[:12]
    window._extend_row(0)
    assert row["cards"] == cards
    control.addItems.assert_called_once_with([{"id": "0"}])
