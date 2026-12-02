# Warm artwork for the first visible cards

Continue Watching and the first Library page tell Arc Server the card size used by Kodi. A server
that supports the hint can prepare the corresponding cached resize before Kodi requests it. The
same sizing code supplies both the hint and the texture URLs, including on a 4K GUI.

Artwork still goes through Kodi's texture cache. Older servers ignore the optional header.
Continue Watching in season-poster mode and subsequent Library pages use ordinary artwork loading.
Kodi adds no requests or logs. The server bounds optional work and logs resize outcomes at debug.
