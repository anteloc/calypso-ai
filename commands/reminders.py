"""Add a to-do, with no due date, to the default list in Reminders.

Runs commands/<platform>/reminders.*, which there is for macOS (Apple Reminders) so far.
"""

import argparse

import _native


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", help='what to do, such as "buy milk"')
    _native.run("reminders", parser.parse_args().task)


if __name__ == "__main__":
    main()
