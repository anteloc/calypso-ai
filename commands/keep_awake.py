"""Keep the computer and its display awake for a while, then let them sleep again.

It returns at once, and keeps them awake from the background, so whoever runs it
can carry on. With --foreground, it stays until the time is up instead.
"""

import argparse
import subprocess
import sys
import time

from wakepy import keep


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--minutes", type=float, default=60, help="how long to keep them awake (default: 60)")
    parser.add_argument("--foreground", action="store_true", help="stay until the time is up")
    args = parser.parse_args()
    if not args.foreground:
        # A copy of this script does the waiting, on its own, so it outlives whoever
        # started it and their Ctrl+C: in a new session on macOS and Linux, or a
        # new process group on Windows.
        subprocess.Popen(
            [sys.executable, __file__, "--minutes", str(args.minutes), "--foreground"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        return
    with keep.presenting():
        time.sleep(args.minutes * 60)


if __name__ == "__main__":
    main()
