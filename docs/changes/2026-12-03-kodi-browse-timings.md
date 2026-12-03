# Diagnose slow Home, Recommended and Library loads

With Kodi debug logging enabled, Home's row requests, Recommended's grouped request,
Library pages, A–Z counts and filter facets record when the HTTP client started, when the complete
response arrived, and elapsed time for headers, body and JSON. Times ending in `at_ms` are
Unix milliseconds. The decimal request ID matches the server's request logs when present.

Row and first-grid bind entries show card creation and list population. A focus entry reports
when navigation first reached the row or grid after binding. Off-screen rows may wait for
user navigation. Focus is a Kodi UI event with no timing for the actual painted frame or poster.
Watch Together's row total also includes any separate title lookups.

Records include row positions and safe request IDs, with no titles, addresses, URLs, or credentials.
