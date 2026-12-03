"""Home: the sidebar and the profile's rows (Continue Watching, each library's newest, the
Watchlist, collections and playlists), arranged as the web does. The focused card's artwork fills
the background, as on the Apple TV. Rows are stacked horizontal lists filled from the server.
"""

import threading
from time import monotonic

import xbmc
import xbmcgui

from arc import artwork
from arc import home as homerows
from arc.focus import shelf_position
from arc import models
from arc import together as wt

from ..compat import T, episode_heading
from ..log import log
from ..timing import report_http
from .base import ACTION_CONTEXT, ACTION_PLAY, ArcWindow, list_item
from .cards import card_list_item

MAX_ROWS = 12
# Each row slot exists three times in the skin: as posters, wide cards and backdrop cards (the
# web's "Backdrops"). Ids are base + slot (1..12). A slot's title and list show themselves once the
# list has cards (a skin condition).
POSTER_LIST_BASE, POSTER_TITLE_BASE = 3000, 3100
THUMB_LIST_BASE, THUMB_TITLE_BASE = 3400, 3500
BACKDROP_LIST_BASE, BACKDROP_TITLE_BASE = 3800, 3900
# A row's style -> its (list, title) bases.
STYLE_BASES = {homerows.POSTER: (POSTER_LIST_BASE, POSTER_TITLE_BASE),
               homerows.THUMB: (THUMB_LIST_BASE, THUMB_TITLE_BASE),
               homerows.BACKDROP: (BACKDROP_LIST_BASE, BACKDROP_TITLE_BASE)}

SIDEBAR = 50
ROWS = 900
BG_FANART = 61
HERO_LOGO = 62
HERO_TITLE = 63
HERO_INFO = 64
HERO_OVERVIEW = 65
HERO_GROUP, HERO_TEXT_GROUP = 67, 68

# Watch Together's row, under Continue Watching while there are rooms (it shows only once it has
# cards).
TOGETHER_ROW = {"id": "together", "source": ("together",), "style": homerows.THUMB, "season_posters": False}
# The play queue's row, first while there's a queue, as the Android app's: the title playing and
# what follows. Selecting a card plays on from it; its menu arranges the queue.
QUEUE_ROW = {"id": "queue", "source": ("queue",), "style": homerows.THUMB, "season_posters": False}

MOVE_ACTIONS = (1, 2, 5, 6)  # left, right, page up, page down
ACTION_UP, ACTION_DOWN = 3, 4


def continue_cards(session, row, timings=None):
    warm = None
    if row["style"] != homerows.POSTER or not row.get("season_posters"):
        warm = artwork.warm_hint(row["style"], session.gui_dimensions)
    entries = session.api.continue_watching(with_up_next=row["source"][1], artwork_warm=warm, timings=timings)
    return [homerows.with_show_art(homerows.card(it)) for it in entries]


class HomeWindow(ArcWindow):
    xml = "script-arc-home.xml"
    ABOVE_ROWS = None   # a control above the rows that Up from the first row goes to
    # The hero's spot at the top of the scrolling rows (script-arc-home.xml): focusing it scrolls
    # back to the hero, and it hands the focus straight on to the first row. None in windows
    # whose rows have no hero above them.
    HERO_SPOT = 66
    rows_height = 1080  # the row list's height (the skin's grouplist 900)
    hero_text = homerows.HERO_TEXT   # the hero's text block's height (the skin's group 68)

    def __init__(self, *args, **kwargs):
        ArcWindow.__init__(self, *args, **kwargs)
        self.startup_shelf = None
        self._row_bound_at = {}
        self.startup_started = None
        self.rows = []            # resolved row specs with their loaded cards
        self.places = []
        self._focused_once = False
        self._refreshing = False
        self._row_generation = 0
        self._last_shelf = None
        self._row = None  # the row with the focus, as of the last key (see on_action)
        self.nav = None           # a callback the app sets: nav(kind, payload)

    def on_init(self):
        self._build_sidebar()
        self.rows = self._wanted_rows()
        self.layout = self._layout_key()
        self.list_control(SIDEBAR).selectItem(2)  # Home is the chosen place
        self._layout_rows()
        # Home starts on its rows: the first row with cards takes focus when it arrives (_fill_row).
        self._load_rows()

    # MARK: - sidebar

    def _build_sidebar(self):
        libs = self.session.ordered_libraries()
        watchlist_at = min(max(int((self.session.prefs or {}).get("watchlist_position") or 0), 0), len(libs))
        # The profile at the top, as Android's and LG/Samsung's; choosing it switches profile.
        profile = self.session.profile or {}
        places = [("profile", profile.get("name", ""), "", None),
                  ("search", T(30080), "search"), ("home", T(30081), "home")]
        middle = []
        for lib in libs:
            # The web and Android apps' icons (Lucide): film, tv, clapperboard for other videos.
            icon = {"shows": "tv", "videos": "clapperboard"}.get(lib.get("kind"), "film")
            middle.append(("library:%s" % lib.get("id"), lib.get("name", ""), icon, lib))
        middle.insert(watchlist_at, ("watchlist", T(30082), "bookmark", None))
        places += middle
        places += [("playlists", T(30083), "list-video"), ("settings", T(30084), "settings")]
        self.places = places
        ctrl = self.list_control(SIDEBAR)
        ctrl.reset()
        from .signin import PROFILE_COLOURS
        colour = PROFILE_COLOURS.get(profile.get("color"), PROFILE_COLOURS["violet"])
        for place in places:
            props = {"icon": place[2], "place": place[0]}
            if place[0] == "profile":
                props.update(colorhex=colour, initial=(profile.get("name") or "?")[:1].upper())
            ctrl.addItem(list_item(place[1], props=props))

    # MARK: - rows

    @staticmethod
    def _bases(row):
        return STYLE_BASES.get(row.get("style"), STYLE_BASES[homerows.POSTER])

    def _list_id(self, idx):
        bases = self._bases(self.rows[idx]) if idx < len(self.rows) else STYLE_BASES[homerows.POSTER]
        return bases[0] + 1 + idx

    def _row_at(self, control_id):
        """The row index a list control belongs to, or None."""
        for base in (POSTER_LIST_BASE, THUMB_LIST_BASE, BACKDROP_LIST_BASE):
            if base < control_id <= base + MAX_ROWS:
                return control_id - base - 1
        return None

    def _layout_rows(self):
        if self.HERO_SPOT is not None:
            # The hero fills the list above the first row, its text moving down with it.
            first = self.rows[0].get("style") if self.rows else homerows.POSTER
            height = homerows.hero_height(first, self.rows_height)
            try:
                self.getControl(HERO_GROUP).setHeight(height)
                self.getControl(HERO_TEXT_GROUP).setPosition(8, height - self.hero_text)
            except Exception:
                pass
        for i in range(MAX_ROWS):
            if i < len(self.rows):
                self.set_label(self._bases(self.rows[i])[1] + 1 + i, self._row_title(self.rows[i]))

    def _clear_slot(self, idx, keep=None):
        """Empties row slot `idx` in every style but `keep` (its title and list hide themselves)."""
        for list_base, _ in STYLE_BASES.values():
            if list_base != keep:
                control_id = list_base + 1 + idx
                self._row_bound_at.pop(control_id, None)
                try:
                    self.list_control(control_id).reset()
                except Exception:
                    pass

    def on_return(self):
        # Refresh the rows in place (Continue Watching changes after playing), keeping the focus.
        self._refreshing = True
        self._load_rows()

    def on_live(self, change):
        """A live update: the rows load again in place, keeping the focus. If the profile's Home
        itself changed (its rows or libraries, from another app), Home closes and the app opens
        it again, built afresh."""
        if not change.touches():
            return
        if self._layout_key() != self.layout:
            log.info("home changed on Arc: rebuilding")
            self.result = "reload"
            self.close()
            return
        self.on_return()

    def _wanted_rows(self):
        rows = self.session.home_rows()
        if self.session.together.available:
            rows = homerows.place_rooms_row(rows, dict(TOGETHER_ROW))
        if self.session.queues_available:
            rows = [dict(QUEUE_ROW)] + rows
        return rows[:MAX_ROWS]

    def _layout_key(self):
        rows = [(r.get("id"), r.get("style")) for r in self._wanted_rows()]
        libs = [(l.get("id"), l.get("name"), l.get("kind")) for l in self.session.ordered_libraries()]
        return rows, libs, (self.session.prefs or {}).get("watchlist_position")

    def _row_title(self, row):
        source = row["source"]
        kind = source[0]
        titles = {"continue": T(30100), "next-up": T(30101), "watchlist": T(30082), "together": T(30330),
                  "queue": T(30630)}
        if kind in titles:
            return titles[kind]
        if kind == "recent":
            return T(30102) % source[1].get("name", "")
        if kind == "seasonal":
            return {"romance": T(30103), "horror": T(30104), "christmas": T(30105)}.get(source[1], "")
        if kind in ("custom", "collection", "playlist"):
            return source[1] if kind == "custom" else source[2]
        return ""

    def _load_rows(self):
        self._row_generation += 1
        generation = self._row_generation
        shelf, self.startup_shelf = self.startup_shelf, None

        def fetch(idx, row):
            label = "%s row %d (%s)" % (type(self).__name__, idx + 1, row["source"][0])
            started = monotonic()
            if shelf is not None and row == shelf[0]:
                try:
                    return shelf[1].result()
                except Exception as error:
                    log.debug("startup Continue Watching failed: %s", type(error).__name__)
                finally:
                    report_http(label + " startup", shelf[2])
            timings = {}
            try:
                return self._fetch_row(row, timings)
            finally:
                report_http(label, timings)
                log.debug("%s fetch finished: load_ms=%d", label, round((monotonic() - started) * 1000))

        for i, row in enumerate(self.rows):
            self.run_async(lambda r=row, idx=i: fetch(idx, r),
                           lambda cards, err, idx=i: self._loaded_row(generation, idx, cards, err))

    def _loaded_row(self, generation, idx, cards, error):
        if generation != self._row_generation or idx >= len(self.rows):
            return
        row = self.rows[idx]
        if error is not None and "cards" in row:
            log.debug("row %d refresh failed: %s", idx, type(error).__name__)
            return
        spoilers = bool((self.session.prefs or {}).get("hide_spoilers"))
        if error is None and row.get("cards") == cards and row.get("hide_spoilers") == spoilers:
            return
        row["hide_spoilers"] = spoilers
        self._fill_row(idx, cards, error)

    def _fetch_row(self, row, timings):
        api = self.session.api
        kind = row["source"]
        name = kind[0]
        if name == "together":
            return self._room_cards(timings)
        if name == "queue":
            return self._queue_cards(timings)
        if name == "continue":
            return continue_cards(self.session, row, timings)
        if name == "next-up":
            return [homerows.card(it) for it in api.next_up(timings=timings)]
        if name == "watchlist":
            return [homerows.card(it) for it in api.watchlist(timings=timings)]
        if name == "recent":
            lib = kind[1]
            if lib.get("kind") == "shows":
                return [homerows.recent_card(rc) for rc in api.recent_shows(lib.get("id"), timings=timings)]
            page = api.items(homerows.library_query(lib, "added", 24), timings=timings)
            return [homerows.card(it) for it in page.get("items", [])]
        if name == "seasonal":
            page = api.items(dict(kind[2], limit="24"), timings=timings)
            return [homerows.card(it) for it in page.get("items", [])]
        if name == "custom":
            page = api.items(homerows.custom_row_query(kind[3], kind[2]), timings=timings)
            return [homerows.card(it) for it in page.get("items", [])]
        if name == "collection":
            data = api.collection(kind[1], timings=timings) or {}
            return [homerows.card(it) for it in data.get("items", [])]
        if name == "playlist":
            data = api.playlist(kind[1], timings=timings) or {}
            return [homerows.card(entry.get("item", {})) for entry in data.get("entries", [])]
        return []

    def _queue_cards(self, timings):
        from arc.queues import PlayQueue
        queue = PlayQueue.current(self.session.api, timings=timings)
        cards = []
        for entry_id, item in (queue.upcoming() if queue is not None else []):
            card = homerows.with_show_art(homerows.card(item, card_id="queue:%s" % entry_id))
            card["queue_entry"] = entry_id
            card["queue_edit"] = queue.editable(entry_id)
            cards.append(card)
        return cards

    def _room_cards(self, timings):
        """Watch Together's row: a card per room (the title's picture, who's hosting), then
        Join with a Code."""
        api = self.session.api
        cards = []
        for room in self.session.together.refresh_rooms(timings=timings):
            summary = room.get("item") or {}
            try:
                item = api.item(summary.get("id")) or summary
            except Exception:
                item = summary
            card = homerows.card(item, card_id="room:%s" % room.get("id"))
            card["room"] = room
            card["label"] = item.get("series_title") or summary.get("title") or item.get("title", "")
            card["subtitle"] = T(30337) if room.get("hosting") else T(30338) % (room.get("host_name") or "")
            card["tag"] = T(30332) if wt.is_playing(room) else T(30330)
            card["progress"] = None
            cards.append(card)
        if cards:
            cards.append({"id": "join-code", "item": {"id": "", "title": T(30342), "kind": "action"},
                          "join_code": True, "label": T(30342), "subtitle": "", "progress": None})
        return cards

    def _fill_row(self, idx, cards, error):
        if error is not None:
            log.debug("row %d failed: %s", idx, type(error).__name__)
            cards = []
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        control_id = self._list_id(idx)
        ctrl = self.list_control(control_id)
        cards = cards or []
        selected = ctrl.getSelectedPosition() if self._refreshing else 0
        keep = shelf_position(row.get("cards", []), cards, selected)
        had_focus = self._refreshing and self._focused_once and self.getFocusId() == control_id
        started = monotonic()
        items = [card_list_item(self.session, card, row["style"], row.get("season_posters", False), shelf=True)
                 for card in cards]
        built = monotonic()
        ctrl.reset()
        ctrl.addItems(items)
        bound = monotonic()
        if items:
            self._row_bound_at[control_id] = bound
            log.debug("%s row %d: %d cards (create %d ms, bind %d ms)",
                      type(self).__name__, idx + 1, len(items), round((built - started) * 1000),
                      round((bound - built) * 1000))
        else:
            self._row_bound_at.pop(control_id, None)
        row["cards"] = cards
        if cards:
            self._focus_memory.remember(control_id, keep)
            if keep != 0:
                ctrl.selectItem(keep)
        if had_focus:
            # Kodi drops the focus from a list while it's emptied and refilled (it hides when
            # empty): give it back, or, if the row is now empty (its last card was removed from
            # Continue Watching), to the nearest row with cards.
            order = [idx] + [j for d in range(1, len(self.rows)) for j in (idx + d, idx - d)
                             if 0 <= j < len(self.rows)]
            for j in order:
                if self.rows[j].get("cards"):
                    self._row = j
                    self.focus_when_visible(self._list_id(j))
                    self._update_hero(j)
                    return
        if not self._focused_once:
            # Rows arrive in any order; the first row (in Home's order) with cards takes focus once
            # every row above it has answered.
            for i, r in enumerate(self.rows):
                if "cards" not in r:
                    break
                if r["cards"]:
                    self._focused_once = True
                    self._row = i
                    self.focus_when_visible(self._list_id(i))
                    self._update_hero(i)
                    return
        focused = self._row_at(self.getFocusId())
        if focused is not None:
            self._update_hero(focused)

    # MARK: - background follows focus

    def onFocus(self, control_id):
        self.restore_focus(control_id)
        if self.HERO_SPOT is not None and control_id == self.HERO_SPOT:
            self._leave_hero_spot()
            return
        idx = self._row_at(control_id)
        if idx is not None:
            bound = self._row_bound_at.pop(control_id, None)
            if bound is not None:
                log.debug("%s row %d focused: since_bind_ms=%d",
                          type(self).__name__, idx + 1, round((monotonic() - bound) * 1000))
            if self.startup_started is not None and idx < len(self.rows) and self.rows[idx].get("cards"):
                log.debug("Home first card focused: %d ms", round((monotonic() - self.startup_started) * 1000))
                self.startup_started = None
            self._last_shelf = idx
            self._update_hero(idx)

    def _leave_hero_spot(self):
        """Hands the focus on from the hero's spot to the first row once the list has scrolled
        back to the top. Not at once: Kodi checks whether a row is on screen against where the
        list is mid-scroll, so focusing the row straight away scrolls only as far as the row."""
        def run():
            if xbmc.Monitor().waitForAbort(0.3) or self._closing:
                return
            first = self._first_row()
            if first is not None and self.getFocusId() == self.HERO_SPOT:
                self._row = first
                self.focus_id(self._list_id(first))
        threading.Thread(target=run, daemon=True).start()

    def _first_row(self):
        """The first row with cards (the one under the hero), or None."""
        for i, r in enumerate(self.rows):
            if r.get("cards"):
                return i
        return None

    def _focus_row(self, idx):
        """Focuses row `idx`; the first row by way of the hero's spot, so the list scrolls back to
        the top and the hero shows again (Kodi would only scroll as far as the row itself)."""
        if self.HERO_SPOT is not None and idx == self._first_row():
            self.focus_id(self.HERO_SPOT)
        else:
            self.focus_when_visible(self._list_id(idx))

    def _update_hero(self, idx):
        if idx >= len(self.rows):
            return
        cards = self.rows[idx].get("cards") or []
        pos = self.list_control(self._list_id(idx)).getSelectedPosition()
        if not (0 <= pos < len(cards)):
            return
        card = cards[pos]
        item = card["item"]
        if self.HERO_SPOT is not None:
            # Below the first row the hero has scrolled away and the artwork dims.
            self.setProperty("scrolled", "" if idx == self._first_row() else "true")
        self.set_image(BG_FANART, self.session.art(card.get("backdrop"), artwork.SCREEN))
        self.set_image(HERO_LOGO, self.session.art(card.get("logo"), (640, 0)))
        self.set_label(HERO_TITLE, "" if card.get("logo") else (item.get("series_title") or item.get("title", "")))
        self.set_label(HERO_INFO, self._hero_info(item))
        overview = item.get("overview") or ""
        if overview and models.spoiler_hidden(self.session.prefs, item):
            overview = T(30440)
        self.set_text(HERO_OVERVIEW, overview)

    def _hero_info(self, item):
        bits = []
        if models.is_episode(item):
            bits.append(episode_heading(item))
        subtitle = models.year_and_edition(item)
        if subtitle:
            bits.append(subtitle)
        for g in (item.get("genres") or [])[:3]:
            bits.append(g)
        return "  ·  ".join(bits)

    # MARK: - input

    def on_click(self, control_id):
        if control_id == SIDEBAR:
            self._open_place(self.list_control(SIDEBAR).getSelectedPosition())
        elif self._row_at(control_id) is not None:
            self._open_card(self._row_at(control_id))

    def _open_place(self, pos):
        if not (0 <= pos < len(self.places)) or not self.nav:
            return
        place = self.places[pos]
        pid = place[0]
        if pid == "home":
            idx = self._last_shelf
            if idx is None or idx >= len(self.rows) or not self.rows[idx].get("cards"):
                idx = self._first_row()
            if idx is not None:
                self._focus_row(idx)
        elif pid == "profile":
            self.result = "switch_profile"
            self.close()
        elif pid.startswith("library:"):
            self.nav("library", place[3])
        else:
            self.nav(pid, None)

    def _open_card(self, idx):
        if idx >= len(self.rows) or not self.nav:
            return
        card = self._focused_card(idx)
        if card and card.get("queue_entry"):
            self.nav("queue_entry", {"entry_id": card["queue_entry"]})
        elif card:
            self.nav("card", card)

    def _focused_card(self, idx):
        cards = self.rows[idx].get("cards") or []
        pos = self.list_control(self._list_id(idx)).getSelectedPosition()
        return cards[pos] if 0 <= pos < len(cards) else None

    def on_action(self, action, code):
        # Kodi handles the key before the add-on hears of it, so the focus here is already where
        # Kodi put it. `self._row` is the row the focus was on before this key.
        before, self._row = self._row, self._row_at(self.getFocusId())
        idx = self._row
        if idx is None:
            if (code == ACTION_UP and self.ABOVE_ROWS is not None and before is not None
                    and before == self._first_row() and self.getFocusId() == self.HERO_SPOT):
                # Up from the first row went to the hero's spot: on to what's above the rows (a
                # library's tabs) rather than back down to the row.
                self.focus_id(self.ABOVE_ROWS)
                return True
            return False
        if code in (ACTION_UP, ACTION_DOWN):
            if before is not None and idx != before:
                # Kodi's own navigation already moved to another row (it does on some Kodi
                # versions): just follow it, or Down would move twice.
                if idx == self._first_row():
                    self._focus_row(idx)   # back up to the hero
                self._update_hero(idx)
                return True
            # Kodi didn't move (it doesn't skip the empty slots everywhere): go to the nearest
            # row with cards ourselves; the grouplist scrolls to it.
            step = 1 if code == ACTION_DOWN else -1
            i = idx + step
            while 0 <= i < len(self.rows):
                if self.rows[i].get("cards"):
                    self._row = i
                    self._focus_row(i)
                    self._update_hero(i)
                    break
                i += step
            else:
                if code == ACTION_UP and self.ABOVE_ROWS is not None:
                    # Up from the first row: to what's above the rows (a library's tabs). Kodi
                    # won't move there out of a row's group by itself.
                    self._row = None
                    self.focus_id(self.ABOVE_ROWS)
            return True
        if code in MOVE_ACTIONS:
            # Kodi has already moved the focus; the background follows it.
            self._update_hero(idx)
            return False
        card = self._focused_card(idx)
        if card and self.nav and (card.get("room") or card.get("join_code")) and \
                (code in ACTION_CONTEXT or code in ACTION_PLAY):
            self.nav("together_card", {"card": card, "menu": code in ACTION_CONTEXT})
            return True
        if card and self.nav and code in ACTION_CONTEXT:
            source = self.rows[idx]["source"]
            continue_row = source[0] == "continue" or source == ("recommended", "continue")
            self.nav("context", {"item": card["item"], "continue_row": continue_row,
                                 "queue_entry": card.get("queue_entry"), "queue_edit": card.get("queue_edit"),
                                 "on_changed": lambda _item, _act: self.on_return()})
            return True
        if card and self.nav and code in ACTION_PLAY and card.get("queue_entry"):
            self.nav("queue_entry", {"entry_id": card["queue_entry"]})
            return True
        if card and self.nav and code in ACTION_PLAY and models.playable(card["item"]):
            self.nav("play", {"item": card["item"], "resume": models.resume_ms(card["item"])})
            return True
        return False

    def on_back(self):
        # Back from a row goes to the sidebar; from the sidebar, leaves the add-on.
        if self.getFocusId() != SIDEBAR:
            self.focus_id(SIDEBAR)
        else:
            self.result = "exit"
            self.close()
