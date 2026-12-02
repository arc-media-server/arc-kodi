# Size Kodi artwork for its UI and reuse the texture cache

Home, library, search, detail and player artwork requests now carry the
dimensions of their slot. The Kodi display mode scales Arc's 1080p layout.
An Android GUI cap takes precedence. Android Auto and unavailable dimensions
use a conservative 1080p ceiling or fallback. The server chooses a cached
size and keeps the image's shape.

Remember the artwork proxy's loopback port in the Kodi add-on profile.
Stable URLs include a server/profile scope, image version and requested size,
so Kodi can reuse its own cached textures after reopening Arc. If that port
is occupied, save a new one. Forward HEAD and cache validation headers so
Kodi can check artwork such as a local poster replaced at the same path.
No session token appears in the image URL or goes to an artwork redirect.

Tests check resolution and URL sizing, real loopback restart and port fallback,
profile and server separation, conditional requests and redirect credentials.
The tests did not run Kodi or measure artwork loading on a device. The proxy
logs a failed state save or artwork fetch at debug level without URLs or tokens.
