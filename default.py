"""Arc for Kodi: the full-screen client. Entry point — hands off to resources/lib/kodi/app.py."""

import os
import sys
from time import monotonic

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))


def main():
    started = monotonic()
    from kodi.app import App
    App().run(started)


if __name__ == "__main__":
    main()
