# Keep Kodi shelf focus when returning and scrolling

Home still checks for changes when it comes back into view. Shelves with the
same cards stay in place, transient refresh failures keep the existing cards,
and superseded responses are ignored. When a shelf changes, retain its
selected card by ID. A shelf refresh no longer grabs focus from the sidebar.
Selecting Home again resumes its last focused shelf.

The Recommended tab's first shelf still sits below its tabs. On later
shelves, the focused shelf lands lower in the viewport from either direction.
The spacing between the first two shelves is preserved.

Checked the generated skin, focus regression tests and full Python suite.
No runtime or physical Kodi device was tested. Logging uses the existing
debug level for failed shelf refreshes.
