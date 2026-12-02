"""Calypso's config file: loading and checking it, and the doctor that looks for trouble.

The file is calypso.toml, next to this one, unless calypso-cli --config names another.
Her settings are in [assistant], her commands in [[commands]] and [[agent_commands]].
In text settings, $user_name and $assistant_name stand for their values (see fill()).
Keys ending in _like are matched by meaning, so anything that means the same counts.
Keys ending in _say are what she says. Every other value is said, run or passed
exactly as written.
"""

import os
import random
import re
import shlex
import shutil
import tomllib
from pathlib import Path
from string import Template

from moonshine_voice import get_tts_voice_catalog

FOLDER = Path(__file__).parent  # Her folder, with calypso.toml and commands/.
# The config file. calypso-cli --config sets CALYPSO_CONFIG, so the programs she
# runs, such as calypso-cli say, use the same file.
PATH = Path(os.environ.get("CALYPSO_CONFIG") or FOLDER / "calypso.toml")

# Her settings, in [assistant], with the defaults for any that the file leaves out.
# Her voice also sets the language she speaks (language_of()).
DEFAULTS = {
    "user_name": "",
    "user_language": "en",
    "assistant_name": "Calypso",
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
PHRASES = tuple(key for key in DEFAULTS if key.endswith("_say"))
# Her spoken replies and the user's examples of voice controls are lists.
LISTS = (*PHRASES, "quit_like", "restart_like")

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

# The two families of commands, as the file names them and as messages do.
FAMILIES = (("commands", "command"), ("agent_commands", "agent command"))
# The keys a command may have, and an agent command.
COMMAND_KEYS = {"description_like", "auth_required", "steps"}
AGENT_KEYS = COMMAND_KEYS | {"model", "effort", "prompt", "agent_voice"}
# An agent command's model: Claude Code's aliases for the latest of each. agents.py takes the same.
MODELS = ("haiku", "sonnet", "opus")
# How hard it thinks: Claude Code's effort levels, lowest first (claude --effort). agents.py takes the same.
EFFORTS = ("low", "medium", "high", "xhigh", "max")
AGENT_EFFORT = "high"  # Unless effort names another.
AGENT_VOICE = "kokoro_bm_lewis"  # The voice agents ask you things in, unless agent_voice names another.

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
# What a run line gets besides the answers and environment variables: no phrases,
# as nothing is said.
RUN_NAMES = {"speech", "user_name", "assistant_name"}


def load():
    """The config file's tables, checked: "assistant", "commands" and "agent_commands".

    "assistant" holds her settings, and each agent command its effort and
    agent_voice, with the defaults for any they leave out.
    """
    try:
        document = tomllib.loads(PATH.read_text())
    except FileNotFoundError:
        raise SystemExit(f"{PATH}: there's no such config file.") from None
    except tomllib.TOMLDecodeError as error:
        raise SystemExit(f"{PATH.name}: {error}.") from None
    if moved := document.keys() & (DEFAULTS.keys() | RENAMED.keys()):
        raise SystemExit(f"{PATH.name}: move {', '.join(sorted(moved))} under [assistant].")
    check_keys(document, {"assistant", "commands", "agent_commands"}, PATH.name)
    check_keys(document.get("assistant", {}), DEFAULTS.keys(), f"{PATH.name} [assistant]")
    settings = DEFAULTS | document.get("assistant", {})
    for key in LISTS:
        if isinstance(settings[key], str):  # A single phrase is a list of one.
            settings[key] = [settings[key]]
    validate_settings(settings)
    document["assistant"] = settings
    document.setdefault("commands", [])
    document.setdefault("agent_commands", [])
    validate_commands(document)
    for command in document["agent_commands"]:
        command.setdefault("effort", AGENT_EFFORT)
        command.setdefault("agent_voice", AGENT_VOICE)
    return document


def check_keys(table, known, where):
    """Stop at a key Calypso doesn't know, and name the new one if it was renamed."""
    for key in sorted(table.keys() - known):
        new = RENAMED.get(key)
        raise SystemExit(f"{where}: rename {key} to {new}." if new else f"{where}: unknown key {key}.")


def validate_settings(settings):
    """Check her settings, from [assistant]."""
    where = f"{PATH.name} [assistant]"
    check_voice(settings["assistant_voice"], f"{where}: assistant_voice")
    if empty := [key for key in LISTS if not settings[key]]:
        raise SystemExit(f"{where}: {', '.join(empty)} need at least one phrase.")


def check_voice(voice, where):
    """Stop unless `voice` is one of Moonshine's kokoro voices."""
    if not (isinstance(voice, str) and voice.startswith("kokoro_") and language_of(voice)):
        raise SystemExit(f"{where} is one of Moonshine's kokoro voices, such as kokoro_bf_isabella; got {voice!r}.")


def language_of(voice):
    """The language a voice speaks, from Moonshine's voice catalog: "en-gb" for
    kokoro_bm_lewis. None if the catalog doesn't have it."""
    languages = [
        language for language, entries in get_tts_voice_catalog().items()
        if any(entry.id == voice for entry in entries)
    ]
    # The catalog lists the Spanish voices for es-ar, es-es and es-mx alike. Kokoro's
    # are Spain's.
    return "es-es" if "es-es" in languages else next(iter(languages), None)


def validate_commands(document):
    """Check [[commands]] and [[agent_commands]] before building Jev's command-matching questions."""
    for family, label in FAMILIES:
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
    check_keys(command, AGENT_KEYS if agent else COMMAND_KEYS, where)
    if not is_text(command.get("description_like")):
        raise SystemExit(f"{where}: provide a description_like for Jev to match.")
    if not isinstance(command.get("auth_required", False), bool):
        raise SystemExit(f"{where}: auth_required is true or false.")
    if command.get("auth_required") and not settings["auth_code_like"].strip():
        raise SystemExit(f"{where}: set auth_code_like, the code auth_required asks for.")
    if agent and command.get("model") not in MODELS:
        raise SystemExit(f"{where}: set model to {', '.join(MODELS[:-1])} or {MODELS[-1]}, the latest of each.")
    # Claude Code ignores an effort it doesn't know, with only a warning, so it's caught here.
    if agent and command.get("effort", AGENT_EFFORT) not in EFFORTS:
        raise SystemExit(f"{where}: set effort to {', '.join(EFFORTS[:-1])} or {EFFORTS[-1]}.")
    if agent and not is_text(command.get("prompt")):
        raise SystemExit(f"{where}: provide the prompt to hand to the agent.")
    if agent:
        check_voice(command.get("agent_voice", AGENT_VOICE), f"{where}: agent_voice")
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
        # what she says is checked for names here. The doctor checks the rest.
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


def doctor():
    """Check the config file as Calypso does when she starts, then for what would go
    wrong only later. Prints what it finds; returns 1 if it found anything, else 0."""
    document = load()  # Stops at the first error, as she does.
    issues = list(potential_issues(document))
    for issue in issues:
        print(f"{PATH.name}: {issue}")
    if not issues:
        print(f"{PATH.name}: no issues found.")
    return 1 if issues else 0


def potential_issues(document):
    """What Calypso accepts when she starts, but that would go wrong once she runs."""
    settings = document["assistant"]
    speaking = settings["user_language"]
    if not os.environ.get("TYPESAFE_API_KEY"):
        yield "TYPESAFE_API_KEY isn't set, and Jev needs it to judge what you say."
    if speaking != "en":
        yield f"[assistant] user_language is {speaking}, and she works well only in English so far."
    voices = {"[assistant] assistant_voice": settings["assistant_voice"]}
    for number, command in enumerate(document["agent_commands"], 1):
        voices[f"agent command {number}: agent_voice"] = command["agent_voice"]
    for where, voice in voices.items():
        language = language_of(voice)
        if language.split("-")[0] != speaking.split("-")[0]:
            yield f"{where} speaks {language}, and you speak {speaking} (user_language)."
    if document["agent_commands"] and not shutil.which("claude"):
        yield "agent commands need Claude Code, and there's no claude command."

    for family, label in FAMILIES:
        for number, command in enumerate(document[family], 1):
            names = {"model", "prompt"} if family == "agent_commands" else set()  # And the answers so far.
            for index, step in enumerate(command["steps"], 1):
                at = f"{label} {number}, step {index}"
                if "run" in step:
                    program = shlex.split(step["run"])[0]
                    # As main.program() runs it: from her folder, or else from PATH.
                    if "$" not in program and not ((FOLDER / program).is_file() or shutil.which(program)):
                        yield f"{at}: there's no program {program}."
                    yield from unfilled(step["run"], names | RUN_NAMES, at)
                if "run_agent" in step:
                    yield from unfilled(step["run_agent"], names | RESERVED, at)
                names |= {step[key] for key in ("save_as", "status_as") if key in step}
            if "prompt" in command:
                yield from unfilled(command["prompt"], names | RESERVED, f"{label} {number}: prompt")


def unfilled(text, names, at):
    """The $names in a run line, run_agent step or prompt that nothing would fill in:
    neither one of `names`, nor an environment variable here and now."""
    for name in sorted(set(Template(text).get_identifiers()) - names - os.environ.keys()):
        yield f"{at}: nothing fills in ${name}. No step saves it, and it isn't an environment variable here."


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
