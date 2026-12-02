#!/usr/bin/env python3
"""Zips the add-on as script.arc/ into dist/, ready for Kodi's "Install from zip file".

    python3 tools/package.py
"""

import argparse
import os
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

INCLUDE = ("addon.xml", "default.py", "LICENSE", "README.md", "resources")
# Never ship these.
SKIP_DIRS = {".git", "__pycache__", "tests", "tools", "docs", "dist", ".github"}
SKIP_EXT = {".pyc", ".pyo"}


def version():
    return ET.parse(os.path.join(ROOT, "addon.xml")).getroot().get("version")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linking-pilot", action="store_true", help="Show staging linking on the setup screen")
    args = parser.parse_args()
    out_dir = os.path.join(ROOT, "dist")
    os.makedirs(out_dir, exist_ok=True)
    zip_path = os.path.join(out_dir, "script.arc-%s.zip" % version())
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for entry in INCLUDE:
            path = os.path.join(ROOT, entry)
            if os.path.isfile(path):
                z.write(path, "script.arc/" + entry)
            else:
                for base, dirs, files in os.walk(path):
                    dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                    for name in files:
                        if os.path.splitext(name)[1] in SKIP_EXT:
                            continue
                        full = os.path.join(base, name)
                        rel = Path(full).relative_to(ROOT).as_posix()
                        member = "script.arc/" + rel
                        if args.linking_pilot and rel == "resources/lib/arc/shared_link.py":
                            source = Path(full).read_text(encoding="utf-8")
                            if source.count("PILOT_BUILD = False") != 1:
                                raise ValueError("Could not enable the shared linking pilot")
                            z.writestr(member, source.replace("PILOT_BUILD = False", "PILOT_BUILD = True"))
                        elif args.linking_pilot and rel == "resources/settings.xml":
                            settings = ET.parse(full).getroot()
                            section = settings.find("./section")
                            section.remove(section.find("./category[@id='linking']"))
                            z.writestr(member, ET.tostring(settings, encoding="utf-8", xml_declaration=True))
                        else:
                            z.write(full, member)
    print("wrote", os.path.relpath(zip_path, ROOT))


if __name__ == "__main__":
    main()
