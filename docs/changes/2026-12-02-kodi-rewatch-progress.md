# Show resume progress on partial rewatches

Use the server's saved position even if a movie or episode was watched on a
previous viewing. Cards give the in-progress bar priority over the watched
badge. The historical watched state is kept for the title and menus.

A regression test checks card progress and the Resume action for a previously
watched movie. No new server or logging behavior. No physical device tested.
