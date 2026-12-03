import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from arc import browse
from arc.focus import FocusMemory


@pytest.fixture
def library(monkeypatch):
    class ArcWindow:
        def __init__(self, session):
            self.session = session
            self._focus_memory = FocusMemory()

        def close(self):
            pass

    mocks = {
        "xbmcgui": SimpleNamespace(),
        "kodi.compat": SimpleNamespace(T=lambda n: "%d title" if n == 30604 else "%d titles" if n == 30605 else str(n)),
        "kodi.log": SimpleNamespace(log=Mock()),
        "kodi.windows.menu": SimpleNamespace(),
        "kodi.windows.base": SimpleNamespace(ArcWindow=ArcWindow, ACTION_CONTEXT=(), ACTION_PLAY=()),
        "kodi.windows.cards": SimpleNamespace(item_list_item=lambda _s, item, _l: item,
                                              grid_list_item=lambda _s, item, _l: item,
                                              set_progress=Mock(), update_list_item=Mock()),
    }
    for name, stub in mocks.items():
        monkeypatch.setitem(sys.modules, name, stub)
    path = Path(__file__).parents[1] / "resources/lib/kodi/windows/library.py"
    spec = importlib.util.spec_from_file_location("kodi.windows.library_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_page_append_binds_once_and_restores_selection(library):
    grid = library.GridWindow(session=SimpleNamespace(library_grid_revision=0))
    grid.items = [{"id": i} for i in range(120)]
    ctrl = Mock()
    ctrl.getSelectedPosition.return_value = 55
    grid.list_control = Mock(return_value=ctrl)
    grid._append_grid_items(grid.items[60:])
    assert [call[0] for call in ctrl.mock_calls] == ["getSelectedPosition", "addItems", "selectItem"]
    ctrl.selectItem.assert_called_once_with(55)
    assert grid._focus_memory.positions[library.GRID] == 55


@pytest.mark.parametrize("stale", [False, True])
def test_reopening_library_restores_cards_and_only_refreshes_if_stale(library, stale):
    items = [{"id": i} for i in range(120)]
    query = browse.LibraryQuery(sort="added")
    session = SimpleNamespace(library_grid_revision=int(stale), library_grids={
        ("shows", None): {"query": query, "items": items, "total": 300, "letters": [],
                          "position": 77, "revision": 0, "facets": {"genres": ["Drama"]}},
    })
    grid = library.LibraryWindow(session=session, library={"id": "shows", "kind": "shows"})
    for name in ("setProperty", "show_tabs", "set_visible", "_show_letters", "_show_count",
                 "focus_when_visible", "refresh", "_load_more", "_refresh_pills", "run_async"):
        setattr(grid, name, Mock())
    ctrl = Mock()
    ctrl.getSelectedPosition.return_value = -1
    grid.list_control = Mock(return_value=ctrl)
    grid.on_init()
    ctrl.addItems.assert_called_once_with(items)
    assert ctrl.selectItem.call_args.args == (77,)
    assert grid.offset == 120 and grid.total == 300 and grid.query.sort == "added"
    assert grid.refresh.call_count == int(stale)
    assert grid.run_async.call_count == int(stale)
    grid._load_more.assert_not_called()


def test_first_page_binds_before_requesting_letter_counts_and_facets(library):
    items = [{"id": "first"}, {"id": "second"}]
    api = Mock()
    api.items.side_effect = [{"items": items, "total": 2}, {"letters": [{"letter": "a", "count": 2}]}]
    session = SimpleNamespace(api=api, library_grid_revision=0, gui_dimensions=(1920, 1080))
    grid = library.LibraryWindow(session=session, library={"id": 1, "kind": "movies"})
    jobs = []
    grid.run_async = lambda work, done: jobs.append((work, done))
    grid.set_label = Mock()
    grid.getFocusId = Mock(return_value=library.SORT)
    grid._append_grid_items = Mock()
    grid._show_letters = Mock()

    grid._load_more()
    grid.set_label.assert_called_once_with(library.EMPTY, "30007")
    assert len(jobs) == 1
    work, done = jobs.pop(0)
    done(work(), None)
    params = api.items.call_args.args[0]
    assert params["limit"] == "24"
    assert "letters" not in params
    grid._append_grid_items.assert_called_once_with(items)
    assert len(jobs) == 2
    api.facets.assert_not_called()

    work, done = jobs.pop(0)
    reply = work()
    assert api.items.call_args.args[0]["letters"] == "1"
    assert api.items.call_args.args[0]["limit"] == "1"
    grid.generation += 1
    done(reply, None)
    assert grid.letter_counts == []
    grid._show_letters.assert_not_called()
