# Draw the Library grid before loading the A–Z rail and filter options

Request and bind 24 cards on the first Library page before asking for letter counts and filter
options. Later pages still fetch 60, and refreshing a grid keeps the current number of cards.
Kodi shows the existing Loading label while the page is pending. The A–Z rail still uses
the current sort and filters, and a response received after a query change is discarded.

Debug logging records first-page response time, first-grid bind time and A–Z request time.
Each log includes only timings and counts, without links or credentials. These measurements
can distinguish a slow server response from a slow Kodi bind. The device speedup is unverified.
