# Keep the Kodi Library grid in place while loading more

Add each page in one Kodi list update, then restore the selected card after
the bind. A refresh with a changed item order tracks the selected title by ID.
Ignore responses for a superseded sort or filter.

Keep up to four Library views in memory for the current Arc session. Reopening
a cached view restores its pages, sort, filters and position. The next view is
fetched normally after a server or profile change. A playback or live update
invalidates the view for background refresh.

Tests cover batched appends, selection restoration and warm tab reopen with
and without an invalidation. No Kodi hardware was used. Logging is unchanged.
