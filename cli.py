"""calypso-cli: Calypso, and her voice and ears for the commands in her config file.

    calypso-cli assistant          # run Calypso
    calypso-cli doctor             # check her config file
    calypso-cli say "Hello world"
    calypso-cli transcribe "What should I write down?" >> ~/notes.txt
    calypso-cli --config work.toml assistant   # with another config file

`say` speaks with her voice. `transcribe` listens, with no wake-up phrase, until
you've finished your sentence, judged just as Calypso judges it, then prints
it. All of them use the settings in her config file, calypso.toml unless
--config names another.
"""

import argparse
import contextlib
import os
import sys
import threading
from functools import partial
from pathlib import Path

from moonshine_voice import DialogRestart

import config
from visualizer import activity, voice_monitor

# main.py loads the config file when first imported, so this module imports it
# only where it's needed: once --config is known.

START = "calypso-cli transcribe"  # Fed to the agent to start listening at once.

# When Calypso runs a command, what the user asked her for: it fills in $speech
# in what calypso-cli says, even inside single quotes.
SPEECH = os.environ.get("speech", "")
# When an agent asks you things, the voice it speaks in (commands/agents.py --voice).
VOICE = os.environ.get("CALYPSO_VOICE")


def say(text, monitor=None):
    """Say `text` with her voice, $user_name, $assistant_name and $speech filled in."""
    import main as calypso

    with calypso.configured_voice(monitor, VOICE) as voice:
        voice.load()
        voice.say(config.fill(text, calypso.SETTINGS, SPEECH))
        voice.wait()


def transcribe(prompt, debug, monitor=None):
    """Say `prompt` (if any), and listen until the user has finished their sentence.

    Returns the sentence, or None if they called it off or went quiet.
    """
    import main as calypso

    prompt = config.fill(prompt, calypso.SETTINGS, SPEECH)
    heard = []
    done = threading.Event()

    def take_down(d, patience):
        try:
            while True:
                try:
                    sentence, _ = yield from calypso.listen(d, patience, prompt)
                    heard.append(sentence)
                    return
                except DialogRestart:
                    # Standalone dictation has one question. Keep its caller waiting.
                    continue
        finally:  # Also when Patience gives up and ends the flow.
            done.set()

    with calypso.assistant(debug, monitor, VOICE) as (agent, patience, _mute):
        agent.listen_for(START, partial(take_down, patience=patience))
        agent.load()
        # The mic opens first, so it's ready the moment she's said the prompt
        # (she mutes it while speaking). There's no wake-up phrase: START starts the flow.
        agent.start_listening()
        with activity(monitor, "Listening"):
            agent.handle_utterance(START)
            agent.on_heard(lambda text: print(f"You: {text}"))  # Set after START, to leave it out.
            done.wait()
    return heard[0] if heard else None


def main():
    parser = argparse.ArgumentParser(
        prog="calypso-cli",
        description="Calypso, and her voice and ears for the commands in her config file.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help=f"her config file (default: {config.PATH})",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="beep whenever she has understood you or not, and print Jev's judgments",
    )
    subcommands = parser.add_subparsers(dest="subcommand", required=True)
    assistant = subcommands.add_parser(
        "assistant", help="run Calypso: listen for her wake-up phrase and do what you ask"
    )
    assistant.add_argument("--no-visualizer", action="store_true", help="use the plain conversation log")
    subcommands.add_parser(
        "doctor", help="check her config file, also for what would go wrong only once she runs"
    )
    saying = subcommands.add_parser("say", help="say a text with her voice")
    saying.add_argument("text", nargs="?", help="what to say; read from stdin if left out")
    listening = subcommands.add_parser(
        "transcribe", help="listen until you've finished your sentence, and print it"
    )
    listening.add_argument("prompt", nargs="?", default="", help="what to say first, once listening")
    for command in (saying, listening):
        command.add_argument("--visualizer", action="store_true", help="show voice waveforms on the terminal")
    args = parser.parse_args()

    if args.config:
        # The programs she runs inherit CALYPSO_CONFIG, so calypso-cli in them uses the same file.
        config.PATH = args.config.resolve()
        os.environ["CALYPSO_CONFIG"] = str(config.PATH)
    if args.subcommand == "doctor":
        sys.exit(config.doctor())  # Needs no Jev: it says whether Jev's key is set.

    import main as calypso

    try:
        if args.subcommand == "assistant":
            calypso.run_assistant(args.debug, not args.no_visualizer)
            return
        calypso.setup(args.debug)
        visualize = args.visualizer and not args.debug
        if args.subcommand == "say":
            text = sys.stdin.read() if args.text is None else args.text
            if text.strip():
                with voice_monitor(calypso.NAME, visualize, file=sys.stderr) as monitor:
                    say(text.strip(), monitor)
        else:
            # Only the sentence goes to stdout, for files and pipes; everything
            # else she prints, like what she hears and says, goes to stderr.
            with contextlib.redirect_stdout(sys.stderr):
                with voice_monitor(calypso.NAME, visualize, file=sys.stderr) as monitor:
                    sentence = transcribe(args.prompt, args.debug, monitor)
            if sentence is None:
                sys.exit(1)
            print(sentence)
    except KeyboardInterrupt:
        sys.exit(130)
    finally:
        calypso.jev.close()


if __name__ == "__main__":
    main()
