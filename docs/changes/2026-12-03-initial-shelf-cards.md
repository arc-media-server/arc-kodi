# Load the first twelve cards on Home and Recommended

Kodi starts each shelf with up to twelve cards. When focus reaches the last five cards in the
batch, it appends another batch to the same list. Movie and custom Home rows use their existing
item paging. Query-backed Recommended rows use the server's smaller preview and existing
continuation route. Other shelves keep the cards Arc already returned and build the later
Kodi cards on demand, including on servers that return the older, larger preview.

The previous Home and Recommended row lengths remain available. Appending retains focus and
shelf order. A refresh keeps the current number of cards when possible. Continuation failures
are recorded at debug level with the row position and error type.
