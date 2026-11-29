"""calypso.toml: Calypso's settings and commands, and the --config mode that sets them up.

Her settings are in [assistant], her commands in [[commands]] and [[agent_commands]].
In text settings, $user_name and $assistant_name stand for their values (see fill()).
Keys ending in _like are matched by meaning, so anything that means the same counts.
Keys ending in _say are what she says. Every other value is said, run or passed
exactly as written.
"""

import queue
import random
import re
import shlex
import tomllib
from pathlib import Path
from string import Template

import langcodes
import questionary
import tomlkit
from moonshine_voice import (
    AgentFlow,
    MicTranscriber,
    TextToSpeech,
    get_tts_voice_catalog,
    supported_languages,
)

PATH = Path(__file__).with_name("calypso.toml")

# Her settings, in [assistant], with the defaults for any that calypso.toml leaves out.
DEFAULTS = {
    "user_name": "",
    "user_language": "en",
    "assistant_name": "Calypso",
    "assistant_language": "en-gb",
    "assistant_voice": "kokoro_bf_isabella",
    "wakeup_like": "$assistant_name",
    "quit_like": ["nah, forget it", "leave it be", "better don't do anything"],
    "restart_like": ["start over", "let's begin from the beginning", "let me say that again", "let me rephrase that"],
    "auth_code_like": "",
    "wakeup_ack_say": ["Yes?"],
    "nudge_say": ["And...?"],
    "goodbye_say": ["Ok, call me if you need something else."],
    "quit_ack_say": ["Sure! We'll leave it here."],
    "dont_know_say": ["I don't know how to do that, let's try again. I've heard: $speech"],
    "ask_again_say": ["I don't get it, could you say it again?"],
    "restart_ack_say": ["Let's start the whole conversation over."],
    "rephrase_ack_say": ["Let's try just this question again."],
    "auth_code_request_say": ["What's the authorization code?"],
    "auth_code_rejected_say": ["Sorry, that's not the code."],
}

# Her phrases, the _say settings: each is a list, and she says one of them, picked at random.
PHRASES = {
    "wakeup_ack_say": "What she answers when woken:",
    "nudge_say": "What she says when you go quiet mid-sentence:",
    "goodbye_say": "What she says when she stops waiting for the rest:",
    "quit_ack_say": "What she says when you call it off:",
    "dont_know_say": "What she says when no command does what you asked, before you try again:",
    "ask_again_say": "What she says when the transcript is garbled and she needs you to repeat it:",
    "restart_ack_say": "What she says when restarting the whole conversation:",
    "rephrase_ack_say": "What she says when retrying just the current question:",
    "auth_code_request_say": "What she asks when a command needs the authorization code:",
    "auth_code_rejected_say": "What she says when the code doesn't match:",
}

# Her spoken replies and the user's examples of voice controls are lists.
LISTS = (*PHRASES, "quit_like", "restart_like")
QUIT_QUESTION = "What you say to call a request off (examples, separated by |):"
RESTART_QUESTION = "What you say to start over (examples, separated by |):"
AUTH_CODE_QUESTION = (
    "The authorization code for commands with auth_required; radio words work best, "
    'such as "Tango Delta six six zero" (empty for none):'
)

# Keys from before they were renamed: _like is matched by meaning, _say is said.
RENAMED = {
    "trigger": "wakeup_like",
    "trigger_like": "wakeup_like",
    "quit_intent": "quit_like",
    "restart_intent": "restart_like",
    "description": "description_like",
    "trigger_ack": "wakeup_ack_say",
    "nudge": "nudge_say",
    "goodbye": "goodbye_say",
    "quit_ack": "quit_ack_say",
    "dont_know": "dont_know_say",
    "ask_again": "ask_again_say",
    "restart_ack": "restart_ack_say",
    "rephrase_ack": "rephrase_ack_say",
    "auth_code_request": "auth_code_request_say",
    "auth_code_rejected": "auth_code_rejected_say",
}

# An agent command's model: Claude Code's aliases for the latest of each. agents.py takes the same.
MODELS = ("haiku", "sonnet", "opus")

# Each kind of step, named by its key: the keys it needs, then the keys it may add.
STEPS = {
    "ask": ({"save_as"}, set()),
    "say": (set(), set()),
    "run": (set(), set()),
    "continue_like": ({"save_as"}, {"say_if_yes", "say_if_no"}),
    "run_agent": ({"save_as"}, {"status_as"}),  # In [[agent_commands]] only.
}
# Names every step can use, so no answer can be saved under them. $goodbye_say
# and the rest of her phrases say one of those phrases.
RESERVED = {"speech", "user_name", "assistant_name", *PHRASES}

TRIES = 3  # Times you say the wake-up phrase when testing it.
TRY_FOR = 15  # Seconds she waits for each try.
WAKEUP_QUESTION = "What you say to wake her up ($assistant_name is her name):"


def load():
    """calypso.toml's tables, checked: "assistant", "commands" and "agent_commands".

    "assistant" holds her settings, with the defaults for any it leaves out.
    """
    document = tomllib.loads(PATH.read_text())
    if moved := document.keys() & (DEFAULTS.keys() | RENAMED.keys()):
        raise SystemExit(f"{PATH.name}: move {', '.join(sorted(moved))} under [assistant].")
    check_renamed(document.get("assistant", {}), f"{PATH.name} [assistant]")
    settings = DEFAULTS | document.get("assistant", {})
    for key in LISTS:
        if isinstance(settings[key], str):  # A single phrase is a list of one.
            settings[key] = [settings[key]]
    document["assistant"] = settings
    document.setdefault("commands", [])
    document.setdefault("agent_commands", [])
    validate_commands(document)
    return document


def check_renamed(table, where):
    """Stop at a key from before the rename, and name the new one."""
    for old, new in RENAMED.items():
        if old in table:
            raise SystemExit(f"{where}: rename {old} to {new}.")


def validate_commands(document):
    """Check [[commands]] and [[agent_commands]] before building Jev's command-matching questions."""
    for family, label in (("commands", "command"), ("agent_commands", "agent command")):
        if not isinstance(document[family], list):
            raise SystemExit(f"{PATH.name}: define {family} with [[{family}]].")
        for number, command in enumerate(document[family], 1):
            where = f"{PATH.name}: {label} {number}"
            validate_command(command, document["assistant"], where, agent=family == "agent_commands")


def validate_command(command, settings, where, agent):
    """Check one command and its steps against her `settings`; `agent` for one of the [[agent_commands]]."""
    if not isinstance(command, dict):
        raise SystemExit(f"{where}: expected a command table.")
    if "ack" in command or "run" in command:
        raise SystemExit(
            f"{where}: move command-level ack and run into steps "
            "as a say step (for a spoken ack) and a run step."
        )
    check_renamed(command, where)
    if not is_text(command.get("description_like")):
        raise SystemExit(f"{where}: provide a description_like for Jev to match.")
    if not isinstance(command.get("auth_required", False), bool):
        raise SystemExit(f"{where}: auth_required is true or false.")
    if command.get("auth_required") and not settings["auth_code_like"].strip():
        raise SystemExit(f"{where}: set auth_code_like, the code auth_required asks for.")
    if agent and command.get("model") not in MODELS:
        raise SystemExit(f"{where}: set model to {', '.join(MODELS[:-1])} or {MODELS[-1]}, the latest of each.")
    if agent and not is_text(command.get("prompt")):
        raise SystemExit(f"{where}: provide the prompt to hand to the agent.")
    if not isinstance(command.get("steps"), list) or not command["steps"]:
        raise SystemExit(f"{where}: provide a nonempty steps list.")

    names = RESERVED | ({"model", "prompt"} if agent else set())
    for index, step in enumerate(command["steps"], 1):
        at = f"{where}, step {index}"
        kinds = step.keys() & STEPS.keys() if isinstance(step, dict) else set()
        if len(kinds) != 1:
            raise SystemExit(f"{at}: expected one of these steps: {', '.join(STEPS)}.")
        (kind,) = kinds
        needed, optional = STEPS[kind]
        if not {kind, *needed} <= step.keys() <= {kind, *needed, *optional}:
            keys = " and ".join(sorted(needed)) or "nothing else"
            extra = f", optionally {' and '.join(sorted(optional))}" if optional else ""
            raise SystemExit(f"{at}: write {kind} with {keys}{extra}.")
        if not all(is_text(value) for value in step.values()):
            raise SystemExit(f"{at}: step values must be nonempty text.")
        if kind == "run_agent" and not agent:
            raise SystemExit(f"{at}: run_agent steps belong in [[agent_commands]], which set the model and prompt.")
        if kind == "run":
            try:
                shlex.split(step["run"])
            except ValueError as error:
                raise SystemExit(f"{at}: can't split the run line into arguments: {error}.") from None
        # run, run_agent and prompts can also use environment variables, so only
        # what she says is checked for names.
        if kind in ("ask", "say", "continue_like"):
            check_names(step[kind], names, at)
        for key in ("save_as", "status_as"):
            if key in step:
                name = step[key]
                if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name in names:
                    raise SystemExit(f"{at}: {key} needs an unused lowercase variable name, got {name!r}.")
                names = names | {name}
        for key in ("say_if_yes", "say_if_no"):
            if key in step:
                check_names(step[key], names, at)


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def check_names(text, names, at):
    """Check that every $name in spoken `text` is available."""
    for name in Template(text).get_identifiers():
        if name not in names:
            raise SystemExit(f"{at}: ${name} is unavailable here. Save it in an earlier ask.")


def save(settings):
    """Write her settings under [assistant] in calypso.toml, keeping its comments and commands."""
    document = tomlkit.parse(PATH.read_text())
    table = document.setdefault("assistant", tomlkit.table())
    for key in DEFAULTS:
        table[key] = settings[key]
    PATH.write_text(tomlkit.dumps(document))


def fill(text, settings, speech="", answers=None):
    """Fill a spoken phrase once, including answers collected earlier in this command.

    `settings` are hers, from [assistant]. $goodbye_say, and each of her other
    phrases, is one of those phrases, picked at random and filled in. Everything
    is filled in one pass, so $$ stays a plain $.
    """
    names = {"user_name": settings["user_name"], "assistant_name": settings["assistant_name"], "speech": speech}
    phrases = {
        key: Template(random.choice(settings[key])).safe_substitute(names)
        for key in Template(text).get_identifiers() if key in PHRASES
    }
    return Template(text).safe_substitute(phrases | (answers or {}) | names)


def one_of(settings, key, speech=""):
    """One of her phrases for `key`, such as "nudge_say", picked at random and filled in."""
    return fill(random.choice(settings[key]), settings, speech)


def kokoro_voices(language):
    """Moonshine's kokoro voices for a speaking language, such as "en-gb"."""
    entries = get_tts_voice_catalog().get(language, [])
    return [entry.id for entry in entries if entry.id.startswith("kokoro_")]


def configure():
    """Ask for each setting, test the wake-up phrase, and save them in calypso.toml."""
    document = load()
    settings = document["assistant"]
    print(f"Setting up {PATH.name}. Enter keeps a value; Ctrl+C quits without saving.\n")
    try:
        settings["user_name"] = ask("Your name (optional):", settings["user_name"])
        settings["user_language"] = pick_language(
            "The language you speak:", supported_languages(), settings["user_language"]
        )
        settings["assistant_name"] = ask("Her name:", settings["assistant_name"], required=True)
        speaking = [language for language in get_tts_voice_catalog() if kokoro_voices(language)]
        settings["assistant_language"] = pick_language(
            "The language she speaks:", speaking, settings["assistant_language"]
        )
        settings["wakeup_like"] = ask(WAKEUP_QUESTION, settings["wakeup_like"], required=True)
        settings["quit_like"] = ask_phrases(QUIT_QUESTION, settings["quit_like"])
        settings["restart_like"] = ask_phrases(RESTART_QUESTION, settings["restart_like"])
        commands = document["commands"] + document["agent_commands"]
        needs_code = any(command.get("auth_required") for command in commands)
        settings["auth_code_like"] = ask(AUTH_CODE_QUESTION, settings["auth_code_like"], required=needs_code)
        print(
            "\nHer phrases: give several by separating them with |, and she picks one at random.\n"
            "$user_name and $assistant_name stand for the names, anywhere in a phrase."
        )
        for key, question in PHRASES.items():
            settings[key] = ask_phrases(question, settings[key])
        settings["assistant_voice"] = pick_voice(settings)
        check_wakeup(settings)
    except KeyboardInterrupt:
        print("\nNothing saved.")
        return
    save(settings)
    print(
        f"\nSaved in {PATH.name}. Run `uv run calypso-cli assistant` (or `uv run main.py`) "
        f"to talk to {settings['assistant_name']}."
    )


def ask(question, default, required=False):
    """Ask for a line of text; Enter keeps `default`."""

    def valid(answer):
        return bool(answer.strip()) or not required or "This one can't be empty."

    return questionary.text(question, default=default, validate=valid).unsafe_ask().strip()


def ask_phrases(question, current):
    """Ask for one phrase or more, separated by |; Enter keeps `current`."""
    answer = ask(question, " | ".join(current), required=True)
    return [phrase.strip() for phrase in answer.split("|") if phrase.strip()] or current


def pick_language(question, languages, current):
    """Pick one of `languages` (codes such as "en-gb"), shown by name."""
    choices = [
        questionary.Choice(langcodes.Language.get(code).display_name(), value=code)
        for code in languages
    ]
    default = current if current in languages else None
    return questionary.select(question, choices, default=default).unsafe_ask()


def pick_voice(settings):
    """Let the user hear her kokoro voices saying her answers when woken, and pick one."""
    voices = kokoro_voices(settings["assistant_language"])
    voice = settings["assistant_voice"] if settings["assistant_voice"] in voices else voices[0]
    phrases = [fill(ack, settings) for ack in settings["wakeup_ack_say"]]
    while True:
        choices = [questionary.Choice(voice_name(v), value=v) for v in voices]
        voice = questionary.select("Her voice (pick one to hear it):", choices, default=voice).unsafe_ask()
        with TextToSpeech().language(settings["assistant_language"]).voice(voice) as speaker:
            speaker.load()  # Downloads the voice the first time.
            for phrase in phrases:
                speaker.say(phrase)
            speaker.wait()
        if questionary.confirm("Keep this voice?").unsafe_ask():
            return voice


def voice_name(voice):
    """A kokoro voice id such as kokoro_bf_isabella, as "Isabella (female)".

    Kokoro ids are kokoro_<language letter><f or m>_<name>.
    """
    _, kind, name = voice.split("_", 2)
    return f"{name.title()} ({'female' if kind[1] == 'f' else 'male'})"


def check_wakeup(settings):
    """Test the wake-up phrase until she wakes up every time, or the user keeps or changes it."""
    print("\nLoading speech recognition and her voice, to test the wake-up phrase...")
    mic = MicTranscriber().language(settings["user_language"])
    mic.load()
    voice = TextToSpeech().language(settings["assistant_language"]).voice(settings["assistant_voice"])
    voice.load()
    try:
        while True:
            woke = test_wakeup(settings, mic, voice)
            if woke == TRIES:
                print("She woke up every time.")
                return
            print(f"She woke up {woke} of {TRIES} times, so she may not hear you.")
            next_step = questionary.select(
                "What now?", ["Test it again", "Change the wake-up phrase", "Keep it anyway"]
            ).unsafe_ask()
            if next_step == "Keep it anyway":
                return
            if next_step == "Change the wake-up phrase":
                settings["wakeup_like"] = ask(WAKEUP_QUESTION, settings["wakeup_like"], required=True)
    finally:
        mic.close()
        voice.close()


def test_wakeup(settings, mic, voice):
    """Have the user say the wake-up phrase TRIES times; return how many times she woke up."""
    wakeup = fill(settings["wakeup_like"], settings)
    tries = queue.Queue()  # (what she heard, whether she woke up)
    heard = []

    def wake(d):
        tries.put((heard[-1], True))
        yield d.say(one_of(settings, "wakeup_ack_say"))

    # Built like the agent in main.py, so she recognizes the wake-up phrase the same way.
    agent = (
        AgentFlow()
        .language(settings["user_language"])
        .use_text_to_speech(voice)
        .use_mic_transcriber(mic)
        .beeps(False)
        .on_heard(heard.append)
        .otherwise(lambda said: tries.put((said, False)))
        .listen_for(wakeup, wake)
    )
    agent.load()
    agent.start_listening()
    print(f'\nSay "{wakeup}" {TRIES} times, pausing after each.')
    woke = 0
    try:
        for _ in range(TRIES):
            try:
                said, woken = tries.get(timeout=TRY_FOR)
            except queue.Empty:
                print(f"  Heard nothing for {TRY_FOR} seconds.")
                continue
            print(f'  Heard "{said}": {"she woke up" if woken else "not her wake-up phrase"}')
            woke += woken
    finally:
        agent.close()
    return woke
