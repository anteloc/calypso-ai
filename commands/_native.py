"""Run a command's implementation for this platform: commands/<platform>/<name>.*

Proxies such as reminders.py hand their arguments to run(), so neither Calypso
nor anyone else who calls them needs to know how each platform does it. An
implementation can be anything that runs on its own: a script with a shebang
and the executable bit on macOS and Linux, or an .exe, .cmd or .bat on Windows.
"""

import subprocess
import sys
from pathlib import Path

# The folder under commands/ for each sys.platform.
PLATFORM = {"darwin": "macos", "linux": "linux", "win32": "windows"}.get(sys.platform, sys.platform)


def run(name, *args):
    """Run commands/<platform>/<name>.* with `args`, and exit with its status."""
    found = sorted(path for path in Path(__file__).with_name(PLATFORM).glob(f"{name}*") if path.stem == name)
    if not found:
        sys.exit(f"{name} isn't available on {PLATFORM} yet: add commands/{PLATFORM}/{name}.<extension>.")
    sys.exit(subprocess.run([found[0], *args]).returncode)
