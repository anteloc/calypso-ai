"""Copy some text to the clipboard, ready to paste into another app."""

import argparse
import os
import sys

import pyperclip


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", help="what to copy")
    text = parser.parse_args().text
    if sys.platform == "darwin":
        # On macOS pyperclip uses pbcopy, which reads text in the locale's encoding.
        os.environ["LC_ALL"] = "en_US.UTF-8"
    pyperclip.copy(text)


if __name__ == "__main__":
    main()
