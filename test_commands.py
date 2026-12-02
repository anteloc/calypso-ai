"""The scripts in commands/: each answers --help, and agents.py drives a stand-in claude."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

COMMANDS = Path(__file__).with_name("commands")

# A stand-in for Claude Code: records how it was called, and prints $CLAUDE_REPLY.
CLAUDE = """#!{python}
import json, os, sys
call = {{"argv": sys.argv[1:], "path": os.environ["PATH"], "cwd": os.getcwd(), "prompt": sys.stdin.read(),
        "voice": os.environ.get("CALYPSO_VOICE")}}
with open(os.environ["CLAUDE_CALL"], "w") as out:
    json.dump(call, out)
print(os.environ["CLAUDE_REPLY"])
"""


class CommandTests(unittest.TestCase):
    def test_every_command_answers_help(self):
        for script in sorted(COMMANDS.glob("[!_]*.py")):
            with self.subTest(script=script.name):
                result = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout)

    def test_a_proxy_with_no_implementation_for_this_platform_says_so(self):
        result = subprocess.run(
            [sys.executable, "-c", "import _native; _native.run('nothing_here')"],
            cwd=COMMANDS, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("nothing_here isn't available on", result.stderr)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        claude = self.directory / "claude"
        claude.write_text(CLAUDE.format(python=sys.executable))
        claude.chmod(0o755)

    def agent(self, reply, path=None, voice=None, effort=None):
        """Run agents.py with the stand-in claude replying `reply`; its exit status and stdout."""
        env = {key: value for key, value in os.environ.items() if key != "CALYPSO_VOICE"} | {
            "PATH": path if path is not None else f"{self.directory}{os.pathsep}{os.environ['PATH']}",
            "CLAUDE_CALL": str(self.directory / "call.json"),
            "CLAUDE_REPLY": reply if isinstance(reply, str) else json.dumps(reply),
        }
        result = subprocess.run(
            [sys.executable, COMMANDS / "agents.py", "--model", "sonnet", "--prompt", "Tidy my desk",
             *(["--voice", voice] if voice else []), *(["--effort", effort] if effort else [])],
            capture_output=True, text=True, env=env,
        )
        return result.returncode, result.stdout.strip()

    def test_reports_like_grep(self):
        for reply, expected in (
            ({"structured_output": {"done": True, "report": " All tidy. "}}, (0, "All tidy.")),
            ({"structured_output": {"done": False, "report": "I may not move files."}}, (1, "I may not move files.")),
            ({"is_error": True, "result": "No such model"}, (2, "The agent failed: No such model")),
            ("Not JSON", (2, "Claude Code exited with status 0, and no report.")),
        ):
            with self.subTest(reply=reply):
                self.assertEqual(self.agent(reply), expected)

    def test_runs_claude_with_your_settings_and_her_voice(self):
        self.agent({"structured_output": {"done": True, "report": "Done."}})
        call = json.loads((self.directory / "call.json").read_text())
        self.assertIsNone(call["voice"])  # So calypso-cli speaks in hers.
        self.assertEqual(call["argv"][call["argv"].index("--effort") + 1], "high")
        self.agent({"structured_output": {"done": True, "report": "Done."}}, voice="kokoro_bm_lewis", effort="max")
        call = json.loads((self.directory / "call.json").read_text())
        self.assertEqual(call["voice"], "kokoro_bm_lewis")
        argv = call["argv"]
        self.assertEqual(argv[argv.index("--effort") + 1], "max")
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        allowed = argv[argv.index("--allowedTools") + 1:argv.index("--append-system-prompt")]
        self.assertEqual(allowed, ["Bash(calypso-cli transcribe *)", "Bash(calypso-cli say *)"])
        self.assertEqual(call["prompt"], "Tidy my desk")
        self.assertEqual(Path(call["cwd"]).resolve(), Path.home().resolve())
        # calypso-cli resolves to the one installed next to this Python.
        self.assertEqual(call["path"].split(os.pathsep)[0], str(Path(sys.executable).parent))

    def test_no_claude_command_is_a_failure_she_can_say(self):
        status, report = self.agent({}, path=str(self.directory / "empty"))
        self.assertEqual((status, report), (2, "Claude Code isn't installed: there's no claude command."))


if __name__ == "__main__":
    unittest.main()
