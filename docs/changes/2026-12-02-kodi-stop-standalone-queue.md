# Keep standalone playback out of the saved Queue after stop

Clean up the single-entry queue that Kodi starts implicitly when a playable
title is opened directly. Keep queues made with Play Next, Add to Queue, Play
All or Shuffle, and keep any items added during playback. Queue cleanup uses the
saved server revision, so a concurrent edit is preserved. Resume state is
saved through the existing progress endpoint.

The queue tests cover stopping a standalone title, protecting explicit and
multi-entry queues, and a concurrent edit. No physical Kodi device was used.
Unexpected cleanup failures are logged at debug level.
