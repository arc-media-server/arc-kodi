# Fetch the destination when jumping to a letter in Kodi

Use the existing title-sorted items API to request the selected letter in the current filter
and direction. Keep the page's absolute offset, so browsing can continue in both directions.
The grid keeps a few previously visited ranges for quick jumps back. Number and symbol groups
use the offset from the letter counts. A filter or sort change discards obsolete responses.

A successful jump logs its item count at debug level. Kodi keeps the existing initial page and
artwork cache. CoreELEC navigation and hardware timing remain to be tested.
