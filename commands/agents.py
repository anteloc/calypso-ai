"""Hand a task to an AI agent, and print its report: agents.py --model MODEL --prompt PROMPT

The agent is Claude Code, run headless (claude -p) in your home folder, with your own
Claude Code settings: the tools they allow run, and anything else is denied, as nobody
is there to approve it (--permission-mode dontAsk). The only thing it may do besides
is talk to you, with calypso-cli transcribe and calypso-cli say: in --voice, or else
in Calypso's.

It prints the agent's report, a sentence or two to read aloud, and exits like grep:
0 if the task is done, 1 if it isn't (the report says why), 2 if the agent failed.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

# Claude Code's aliases for the latest of each model.
MODELS = ["haiku", "sonnet", "opus"]

# What the agent may do besides what your Claude Code settings allow: talk to you.
VOICE = ["Bash(calypso-cli transcribe *)", "Bash(calypso-cli say *)"]

INSTRUCTIONS = """\
You were asked this by voice, through Calypso, a voice assistant, and nobody is at \
the keyboard to approve anything. Do the task if you can.

If you need something from the user to do it, ask them with \
`calypso-cli transcribe "<one short question>"`: Calypso says the question aloud and \
prints their answer. Ask only what you can't find out yourself, one question at a time. \
If it exits with status 1, they called it off: stop, and say so in your report. Before \
a long step, you may tell them what you're doing with `calypso-cli say "<a short sentence>"`.

End with your report: a sentence or two of plain text, to be read aloud, with no \
Markdown, lists or code. Set done to true only if you did the whole task."""

# The report the agent ends with, as structured output (claude --json-schema).
REPORT = {
    "type": "object",
    "properties": {
        "done": {"type": "boolean", "description": "Whether the whole task is done."},
        "report": {"type": "string", "description": "What happened, in a sentence or two to read aloud."},
    },
    "required": ["done", "report"],
}


def run_claude(model, prompt, voice, timeout):
    """Have Claude Code do `prompt`, talking to you in `voice` (Calypso's if None).
    Returns whether it's done, and its report.

    Raises RuntimeError, saying why, if the agent couldn't run or report.
    """
    command = [
        "claude", "-p", "--model", model, "--output-format", "json",
        "--permission-mode", "dontAsk", "--allowedTools", *VOICE,
        "--append-system-prompt", INSTRUCTIONS, "--json-schema", json.dumps(REPORT),
    ]
    # calypso-cli is installed next to the Python running this, whoever started it.
    env = os.environ | {"PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])}
    if voice:
        env["CALYPSO_VOICE"] = voice  # What calypso-cli speaks in.
    try:
        result = subprocess.run(
            command, input=prompt, capture_output=True, text=True,
            cwd=Path.home(), env=env, timeout=timeout,
        )
    except FileNotFoundError:
        raise RuntimeError("Claude Code isn't installed: there's no claude command.") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"The agent didn't finish within {timeout:g} seconds.") from None
    print(result.stderr, end="", file=sys.stderr)  # For the log, not to be read aloud.
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Claude Code exited with status {result.returncode}, and no report.") from None
    output = response.get("structured_output")
    if response.get("is_error") or not isinstance(output, dict):
        raise RuntimeError(f"The agent failed: {response.get('result') or response.get('subtype') or 'no report'}")
    return output["done"], output["report"].strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--model", required=True, choices=MODELS, help="the Claude model: the latest haiku, sonnet or opus"
    )
    parser.add_argument("--prompt", required=True, help="the task, in your own words")
    parser.add_argument("--voice", help="the kokoro voice it asks you things in (default: Calypso's)")
    parser.add_argument("--timeout", type=float, default=600, help="seconds to wait for the agent (default: 600)")
    args = parser.parse_args()
    try:
        done, report = run_claude(args.model, args.prompt, args.voice, args.timeout)
    except RuntimeError as error:
        print(error)
        sys.exit(2)
    print(report)
    sys.exit(0 if done else 1)


if __name__ == "__main__":
    main()
