from arc import menus


def test_movie_unplayed():
    m = {"id": "m", "kind": "movie"}
    assert menus.card_actions(m) == ["play", "watched", "watchlist_add"]


def test_movie_in_progress_on_continue_row():
    m = {"id": "m", "kind": "movie", "user_data": {"position_ms": 60000}, "runtime_min": 100}
    assert menus.card_actions(m, continue_row=True) == ["resume", "from_start", "watched", "watchlist_add",
                                                       "view_details", "remove_continue"]


def test_episode_offers_its_show_but_no_watchlist():
    e = {"id": "e", "kind": "episode", "parent_id": "s", "series_title": "Firefly",
         "user_data": {"played": True}}
    assert menus.card_actions(e) == ["play", "unwatched", "go_to_show"]
    assert menus.show_ref(e) == {"id": "s", "kind": "series", "title": "Firefly", "images": {}}
    e["images"] = {"primary": "/still", "series_backdrop": "/bd", "series_logo": "/logo"}
    assert menus.show_ref(e)["images"] == {"backdrop": "/bd", "logo": "/logo"}


def test_series_watched_and_watchlisted():
    s = {"id": "s", "kind": "series", "user_data": {"watchlisted": True}}
    assert menus.card_actions(s) == ["watched", "watchlist_remove"]


def test_on_page_leaves_out_play_and_show():
    e = {"id": "e", "kind": "episode", "parent_id": "s"}
    assert menus.card_actions(e, on_page=True) == ["watched"]


def test_episode_on_its_show_page():
    e = {"id": "e", "kind": "episode", "parent_id": "s"}
    assert menus.card_actions(e, in_show=True) == ["play", "watched"]


def test_watch_together_offered_for_films_and_episodes():
    m = {"id": "m", "kind": "movie", "playable": True}
    assert menus.card_actions(m, together=True)[-1] == "watch_together"
    assert "watch_together" not in menus.card_actions(m)
    s = {"id": "s", "kind": "series"}
    assert "watch_together" not in menus.card_actions(s, together=True)


def test_add_to_playlist_for_what_a_playlist_holds():
    m = {"id": "m", "kind": "movie"}
    assert menus.card_actions(m, playlists=True) == ["play", "watched", "watchlist_add", "add_to_playlist"]
    s = {"id": "s", "kind": "series"}
    assert "add_to_playlist" in menus.card_actions(s, playlists=True)
    assert "add_to_playlist" not in menus.card_actions({"id": "c", "kind": "collection"}, playlists=True)
    assert "add_to_playlist" not in menus.card_actions(m)


def test_queue_actions():
    m = {"id": "m", "kind": "movie"}
    assert menus.card_actions(m, queue=True)[-2:] == ["play_next", "add_to_queue"]
    edit = {"earlier": True, "later": False, "remove": True}
    assert menus.card_actions(m, queue_edit=edit)[-2:] == ["queue_earlier", "queue_remove"]
