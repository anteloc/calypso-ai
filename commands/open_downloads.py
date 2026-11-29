"""Open the Downloads folder in the file manager: Finder, Explorer, Files..."""

import argparse
import sys

import click
import platformdirs


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.exit(click.launch(platformdirs.user_downloads_dir()))  # Opens it in its default app.


if __name__ == "__main__":
    main()
