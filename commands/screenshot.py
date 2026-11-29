"""Take a screenshot of the main display, save it on the Desktop as a PNG, and print where."""

import argparse
from datetime import datetime
from pathlib import Path

import platformdirs
from PIL import ImageGrab


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    path = Path(platformdirs.user_desktop_dir()) / f"Screenshot {datetime.now():%Y-%m-%d at %H.%M.%S}.png"
    ImageGrab.grab().save(path)
    print(path)


if __name__ == "__main__":
    main()
