"""Search the web for some words, in the default browser."""

import argparse
import sys
import webbrowser
from urllib.parse import urlencode

SEARCH = "https://www.google.com/search?"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help='what to search for, such as "train times to London"')
    if not webbrowser.open(SEARCH + urlencode({"q": parser.parse_args().query})):
        sys.exit("Found no web browser to open.")


if __name__ == "__main__":
    main()
