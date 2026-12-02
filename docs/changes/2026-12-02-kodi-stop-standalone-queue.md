# Keep ordinary playback out of the Queue

Start titles directly without creating a queue. Reattach an existing queue if
the title being resumed is its current entry. Play All, Shuffle, Play Next and
Add to Queue still use the queue. Unrelated playback leaves it available.
Stopping the last started entry clears that queue and keeps any saved resume
point in Continue Watching. Queues with upcoming entries remain available.

Home's queue menu can remove the last entry, including one left by an older
build. Both cleanup paths use the server's revision so a concurrent queue edit
is preserved. Unexpected stop cleanup failures log at debug level.

The Python suite covers last-entry cleanup, upcoming entries, concurrent
edits and manual removal. No physical Kodi device was used.
