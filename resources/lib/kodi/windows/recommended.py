"""Library Recommended shelves directly under the tab pills, as on Android TV."""

import time

from arc import recommended
from arc.home import INITIAL_CARDS, card
from arc.recommended import RECOMMENDED_PAGE_END

from ..compat import T
from ..log import log
from . import home
from .library import TAB_BASE, TABS, TabsMixin

STATUS = 69

# The Kodi side's words for arc/recommended.py's title keys.
TITLE_STRINGS = {
    "continue": 30232, "recently_released": 30233, "recently_added": 30234, "start_watching": 30235,
    "because_you_watched": 30236, "top_rated_movies": 30237, "top_rated_shows": 30238,
    "recently_watched": 30239, "recently_watched_episodes": 30240, "rediscover": 30241,
    "more_in_genre": 30242, "top_movies_in_genre": 30243, "top_shows_in_genre": 30244,
    "top_movies_with": 30245, "top_movies_by": 30246, "top_shows_with": 30247, "top_shows_by": 30248,
    "top_unwatched": 30249,
}


class RecommendedWindow(TabsMixin, home.HomeWindow):
    xml = "script-arc-library-rows.xml"
    HERO_SPOT = None
    ABOVE_ROWS = TABS   # Up from the first row: the library's tabs

    def __init__(self, *args, **kwargs):
        self.library = kwargs.pop("library")
        self.tab = "recommended"
        home.HomeWindow.__init__(self, *args, **kwargs)

    def on_init(self):
        self.show_tabs()
        cached = self.session.recommended.get(self.library.get("id"))
        if cached is not None:
            # Shown at once from the last visit; the fresh rows replace them in place.
            self._show(cached)
            self._refreshing = True
        else:
            self.set_label(STATUS, T(30007))
        self._load()

    def on_live(self, change):
        if change.touches(self.library.get("id")):
            self.on_return()

    def on_return(self):
        # Progress and watched state may have changed: load the rows again, keeping the focus.
        self._refreshing = True
        self._load()

    def _load(self):
        self._row_generation += 1
        generation = self._row_generation

        shown = [len(row.get("cards", [])) for row in self.rows]
        limit = min(RECOMMENDED_PAGE_END, max([INITIAL_CARDS] + shown))

        def fetch():
            started = time.time()
            page = self.session.api.recommended(self.library.get("id"), limit=limit)
            return page, int((time.time() - started) * 1000)

        self.run_async(fetch, lambda result, error: self._loaded(generation, result, error))

    def _loaded(self, generation, result, error):
        if generation != self._row_generation:
            return
        if error is not None:
            log.warning("library recommended failed: %s", type(error).__name__)
            if self.rows:
                return  # keep what's showing
            result = ({}, 0)
        page, took = result
        if took >= 1000:
            # Arc took a while: the server's own log says why (its "recommended rows" line).
            log.info("library recommended took %d ms", took)
        started = time.time()
        rows = recommended.rows(page, self.library)[:home.MAX_ROWS]
        self.session.recommended[self.library.get("id")] = rows
        self._show(rows)
        log.debug("library recommended: %d rows, fetched in %d ms, shown in %d ms",
                  len(rows), took, int((time.time() - started) * 1000))

    def _show(self, rows):
        self.set_label(STATUS, "" if rows else T(30231))
        old_layout = [(r["id"], r["style"], r.get("season_posters")) for r in self.rows]
        new_layout = [(r["id"], r["style"], r.get("season_posters")) for r in rows]
        layout_changed = old_layout != new_layout
        if layout_changed:
            self._refreshing = False
            self._focused_once = False
            self.rows = [{k: v for k, v in row.items() if k != "cards"} for row in rows]
            self._layout_rows()
        for i, row in enumerate(rows):
            if layout_changed:
                self._clear_slot(i, keep=self._bases(row)[0])
            else:
                current = self.rows[i]
                if current.get("title") != row.get("title"):
                    current["title"] = row.get("title")
                    self.set_label(self._bases(row)[1] + 1 + i, self._row_title(current))
            cards = [dict(c) for c in row["cards"]]
            more = bool(row.get("pageable") and row.get("id") and len(cards) < RECOMMENDED_PAGE_END)
            self._loaded_row(self._row_generation, i, cards, more, None)
        if layout_changed:
            for i in range(len(rows), home.MAX_ROWS):
                self._clear_slot(i)
        self._refreshing = False
        if not rows:
            self._focused_once = False
            self._row = None
            self.focus_id(TAB_BASE)

    def _fetch_more(self, row, offset, limit):
        limit = min(limit, RECOMMENDED_PAGE_END - offset)
        page = self.session.api.recommended_row(self.library.get("id"), row["id"], offset, limit)
        cards = [card(it) for it in page.get("items", [])]
        return cards, bool(cards) and page.get("has_more", False) and offset + len(cards) < RECOMMENDED_PAGE_END

    def _update_hero(self, idx):
        # Recommended card focus leaves the library background alone.
        pass

    def _row_title(self, row):
        key, name = row.get("title") or (None, "")
        if key is None:
            return name or ""
        text = T(TITLE_STRINGS[key])
        return text % name if "%s" in text else text

    def onFocus(self, control_id):
        self.tab_focused(control_id)
        home.HomeWindow.onFocus(self, control_id)

    def on_action(self, action, code):
        if code == home.ACTION_DOWN and self._row is None:
            # Kodi remembers a grouplist's last child. Coming down from the tabs starts at the top.
            first = self._first_row()
            if first is not None:
                self._row = first
                self._focus_row(first)
                return True
        return super().on_action(action, code)

    def on_click(self, control_id):
        if self.tab_at(control_id):
            self.tab_clicked(control_id)
        else:
            home.HomeWindow.on_click(self, control_id)

    def on_back(self):
        self.result = "back"
        self.close()
