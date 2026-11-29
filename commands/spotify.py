"""Open Spotify and start playing.

Runs commands/<platform>/spotify.*, which there is for macOS so far.
"""

import argparse

import _native


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    _native.run("spotify")


if __name__ == "__main__":
    main()
