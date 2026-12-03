"""Size Arc artwork requests for Kodi's 1920×1080 skin coordinate space."""

import re
from urllib import parse

SKIN_WIDTH, SKIN_HEIGHT = 1920, 1080
POSTER = (244, 366)
THUMB = (464, 261)
BACKDROP = (533, 300)
SCREEN = (SKIN_WIDTH, SKIN_HEIGHT)
CARD_SLOTS = {"poster": POSTER, "thumb": THUMB, "backdrop": BACKDROP}

_SIZABLE = re.compile(
    r"^/(?:api/(?:v1/)?)?(?:(?:items|collections)/[^/]+/images/[a-z_]+"
    r"|people/[^/]+/image|series/[^/]+/seasons/[0-9]+/image)$"
)


def gui_dimensions(width, height, limit=0, android=False):
    """Use Kodi's display mode, respecting a separate Android GUI cap when known."""
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError):
        return SCREEN
    if width <= 0 or height <= 0:
        return SCREEN
    # Kodi reports the output mode here. On Android Auto, Kodi can render to a smaller
    # surface than the display, so default to 1080p unless Unlimited is configured.
    if limit not in (720, 1080, 9999):
        limit = 1080 if android else 2160
    ceiling = min(limit, 2160)
    ratio = min(1.0, ceiling / height, 3840 / width)
    return max(1, round(width * ratio)), max(1, round(height * ratio))


def slot_dimensions(slot, gui):
    """Map a skin slot to pixels using the same rounding for warming and display."""
    width, height = slot
    return (max(1, (width * gui[0] + SKIN_WIDTH - 1) // SKIN_WIDTH),
            (height * gui[1] + SKIN_HEIGHT - 1) // SKIN_HEIGHT)


def warm_hint(style, gui):
    slot = CARD_SLOTS.get(style)
    if slot:
        return "%s %d %d" % ((style,) + slot_dimensions(slot, gui))
    return None


def sized_url(path, slot, gui):
    """Keep the image version and request enough pixels to fill the rendered slot."""
    if not path or not slot:
        return path
    try:
        url = parse.urlsplit(path)
    except ValueError:
        return path
    if url.scheme or url.netloc or not _SIZABLE.fullmatch(url.path):
        return path
    existing = dict(parse.parse_qsl(url.query, keep_blank_values=True))
    if "w" in existing:
        return path
    width, height = slot_dimensions(slot, gui)
    params = [("w", width)]
    if height > 0 and "h" not in existing:
        params.append(("h", height))
    query = (url.query + "&" if url.query else "") + parse.urlencode(params)
    return url._replace(query=query).geturl()
