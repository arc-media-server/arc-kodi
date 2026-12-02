# Explain remote pairing failures in Kodi

Show which step failed and, when known, whether the cause was device
cryptography, certificate verification, network access, an HTTP status or an
unexpected response. Kodi records the failure stage and classification in its
own log. The logs and messages leave out URLs, codes, response bodies and tokens.

The existing destination, certificate checks and approval steps still apply.
Tests exercise the failure classifications with injected responses.
