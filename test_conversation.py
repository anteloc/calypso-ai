"""Drive the real Moonshine dialog with text, a manual clock and local Jev decisions."""

import contextlib
import io
import os
import shlex
import subprocess
import sys
import unittest
from contextlib import contextmanager, nullcontext, redirect_stdout
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from rich.color import Color
from rich.console import Console
from visualizer import AQUA, LIGHT_GREY, VoiceMonitor

with patch.dict(os.environ, TYPESAFE_API_KEY="offline-test"):
    import main
    import cli
import config

# Run steps run with no shell. This one appends its arguments after the first,
# a file, joined by |.
RECORD = "import sys\nwith open(sys.argv[1], 'a') as out:\n    out.write('|'.join(sys.argv[2:]))\n"
# A stand-in for commands/agents.py: reports its prompt, effort and voice, and exits with
# the status the prompt ends with.
AGENT = (
    "import sys\nargs = sys.argv\nprompt = args[args.index('--prompt') + 1]\n"
    "print(prompt, 'with', args[args.index('--effort') + 1], 'in', args[args.index('--voice') + 1])\n"
    "sys.exit(int(prompt[-1]))\n"
)
SAYS_YES = ("sure", "Tango Delta 660")  # What the fake Jev takes for yes: to go on, or the code.


class ConversationTests(unittest.TestCase):
    def setUp(self):
        self.timers = []
        self.spoken = []
        self.errors = []
        self.mic_muting = []
        self.steps = [{"run": "true"}]
        self.agent = (
            main.CalypsoAgent().microphone(False).speech(False).use_embeddings(False).beeps(False)
            .speak_with(self.spoken.append).on_error(self.errors.append)
        )
        self.patience = main.Patience(self.agent)
        self.agent.listen_for("Calypso", partial(main.converse, patience=self.patience, mute=self.mic_muting.append))
        self.addCleanup(self.agent.close)
        self.addCleanup(self.agent.cancel)
        self.enterContext(patch("main.SETTINGS", config.DEFAULTS))
        self.enterContext(patch("main.threading.Timer", side_effect=self.timer))
        self.command = {"description_like": "Test command", "steps": self.steps}
        self.enterContext(patch("main.COMMANDS", [self.command]))
        self.jev = self.enterContext(patch.object(main.jev, "system_one", side_effect=self.score))

    def timer(self, seconds, callback):
        # fire() may be called after cancel() to exercise a callback already in flight.
        timer = SimpleNamespace(seconds=seconds, fire=callback, start=lambda: None, cancel=lambda: None)
        self.timers.append(timer)
        return timer

    def score(self, *, state, questions):
        self.command["steps"] = self.steps
        latest = state.get("latest", state["said"])
        probabilities = {key: 0.0 for key in questions if key != "restart"}
        probabilities["yes"] = float(state["said"] in SAYS_YES)
        probabilities["finished"] = float(not latest.endswith("...") and latest != "Search on the")
        probabilities["quits"] = float(latest == "forget it")
        if "command 0" in questions:
            probabilities["command 0"] = float(state["said"] != "unmatched request")
        if "coherent" in questions:
            probabilities["coherent"] = float(latest != "word salad")
        restart = {"start over": "conversation", "let me say that again": "answer"}.get(latest, "neither")
        return SimpleNamespace(
            nouls={key: SimpleNamespace(noul=p) for key, p in probabilities.items()},
            choices={"restart": SimpleNamespace(choice=restart, probabilities={restart: 1.0})},
        )

    def hear(self, *lines):
        for line in lines:
            self.patience.on_line_started(None)
            self.agent.handle_utterance(line)
            self.assertEqual(self.errors, [])

    def test_assistant_caption_tracks_waking_and_sleeping_between_stt_updates(self):
        monitor = VoiceMonitor(main.NAME, wake_phrase=main.WAKEUP)
        console = Console(width=80, height=24)
        monitor.user.set_caption("A partial sentence")

        def caption_color():
            return next(segment.style.color for segment in console.render(monitor) if "A partial sentence" in segment.text)

        def conversation(_seconds):
            self.assertEqual(caption_color(), Color.parse(LIGHT_GREY))
            self.hear(main.WAKEUP)
            self.assertEqual(caption_color(), Color.parse(AQUA))
            self.hear("forget it")
            self.assertEqual(caption_color(), Color.parse(LIGHT_GREY))
            raise KeyboardInterrupt

        audio = (self.agent, self.patience, self.mic_muting.append)
        with (
            patch.object(main, "voice_monitor", return_value=nullcontext(monitor)),
            patch.object(main, "assistant", return_value=nullcontext(audio)),
            patch.object(self.agent, "start_listening"),
            patch("main.time.sleep", side_effect=conversation),
            redirect_stdout(io.StringIO()) as output,
        ):
            main.run_assistant()
        self.assertEqual(output.getvalue(), "")

    def test_consecutive_questions_and_ordered_scripts(self):
        with TemporaryDirectory() as directory:
            out = Path(directory) / "trip"
            record = Path(directory) / "record.py"
            record.write_text(RECORD)
            self.steps = [
                {"ask": "Where?", "save_as": "destination"},
                {"ask": "When for $destination?", "save_as": "dates"},
                {"ask": "What activity?", "save_as": "activity"},
                {"run": f"{shlex.quote(str(record))} $out $activity"},
                {"ask": "Anything else for $dates?", "save_as": "note"},
                {"run": f"{shlex.quote(str(record))} $out '' $note $speech"},
                {"say": "Saved $destination for $dates."},
            ]
            self.enterContext(patch.dict(os.environ, out=str(out)))
            self.hear("Calypso", "save a trip", "Menorca")
            self.assertEqual(self.spoken[-1], "When for Menorca?")
            self.hear("I'd like...")
            self.timers[-1].fire()
            self.hear("to travel...")
            state = self.jev.call_args.kwargs["state"]
            self.assertEqual(state["asked"], "When for Menorca?")
            self.assertEqual(state["earlier"], "I'd like...")
            self.assertEqual(state["latest"], "to travel...")
            self.assertFalse(out.exists())
            self.assertNotIn("What activity?", self.spoken)
            self.hear("next June")
            self.assertEqual(self.spoken[-1], "What activity?")
            activity = """R&D "walks" + 50%? #café $(echo unexpected) $speech"""
            self.hear(activity)
            self.assertEqual(out.read_text(), activity)
            self.assertEqual(self.spoken[-1], "Anything else for I'd like... to travel... next June?")
            self.hear("open the calendar")
            self.assertEqual(out.read_text(), activity + "|open the calendar|save a trip")
            self.assertEqual(self.spoken[-1], "Saved Menorca for I'd like... to travel... next June.")
            self.assertEqual(sum("command 0" in call.kwargs["questions"] for call in self.jev.call_args_list), 1)
            self.assertEqual(self.mic_muting, [True, False, True, False])
            self.assertFalse(self.agent.is_active)

    def test_silence_before_and_during_an_answer(self):
        self.steps = [
            {"ask": "First?", "save_as": "first"},
            {"ask": "Second?", "save_as": "second"},
            {"say": "Done"},
        ]
        self.hear("Calypso")
        wake = self.spoken[-1]
        reminder = self.timers[-1]
        self.assertEqual(reminder.seconds, 4)
        reminder.fire()
        self.assertEqual(self.spoken, [wake, wake])
        expired = self.timers[-1]
        self.assertEqual(expired.seconds, 7)
        self.hear("ask me", "one")
        expired.fire()
        self.assertEqual(self.spoken[-1], "Second?")
        self.hear("part...")
        self.timers[-1].fire()
        self.assertEqual(self.spoken[-1], main.one_of("nudge_say", "part..."))
        self.timers[-1].fire()
        self.assertEqual(self.spoken[-1], main.one_of("goodbye_say", "part..."))
        self.assertFalse(self.agent.is_active)
        self.assertNotIn("Done", self.spoken)

    def test_a_matching_opening_fragment_waits_for_completion(self):
        self.steps = [{"ask": "Search for what?", "save_as": "query"}]
        self.hear("Calypso", "Search on the")
        self.assertNotIn("Search for what?", self.spoken)
        self.timers[-1].fire()
        self.hear("internet")
        self.assertEqual(self.jev.call_args.kwargs["state"]["said"], "Search on the internet")
        self.assertEqual(self.spoken[-1], "Search for what?")
        self.timers[-1].fire()
        self.assertEqual(self.spoken[-2:], ["Search for what?", "Search for what?"])
        self.timers[-1].fire()
        self.assertFalse(self.agent.is_active)
        self.assertEqual(self.jev.call_count, 2)

    def test_quit_and_restart_discard_answers(self):
        self.steps = [
            {"ask": "Where?", "save_as": "place"},
            {"ask": "When for $place?", "save_as": "date"},
            {"say": "Saved $place $date"},
        ]
        self.hear("Calypso", "plan", "Rome", "forget it")
        self.assertEqual(self.spoken[-1], main.one_of("quit_ack_say", "forget it"))
        self.assertFalse(self.agent.is_active)
        self.hear("Calypso", "plan", "Paris", "start over")
        self.assertEqual(self.spoken[-2:], [main.one_of("restart_ack_say"), main.one_of("wakeup_ack_say")])
        self.hear("plan", "London", "tomorrow")
        self.assertEqual(self.spoken[-1], "Saved London tomorrow")
        self.assertFalse(self.agent.is_active)

    def test_rephrasing_and_garbled_replies_retry_only_the_current_question(self):
        self.steps = [
            {"ask": "Where?", "save_as": "place"},
            {"ask": "When for $place?", "save_as": "date"},
            {"say": "Saved $place $date"},
        ]
        self.hear("Calypso", "plan", "Paris", "I might...", "let me say that again")
        self.assertEqual(self.spoken[-2:], [main.one_of("rephrase_ack_say"), "When for Paris?"])
        self.hear("garbled...")
        self.assertNotIn("earlier", self.jev.call_args.kwargs["state"])
        self.assertNotIn("coherent", self.jev.call_args.kwargs["questions"])
        stale = self.timers[-1]
        self.hear("word salad")
        self.assertEqual(self.spoken[-1], main.one_of("ask_again_say"))
        stale.fire()
        self.hear("tomorrow")
        self.assertEqual(self.jev.call_args.kwargs["state"]["asked"], "When for Paris?")
        self.assertNotIn("earlier", self.jev.call_args.kwargs["state"])
        self.assertEqual(self.spoken[-1], "Saved Paris tomorrow")

    def test_garbled_opening_retries_without_another_wake_word(self):
        self.steps = [{"say": "Heard $speech"}]
        self.hear("Calypso", "garbled...", "word salad")
        self.assertTrue(self.agent.is_active)
        self.assertEqual(self.spoken[-1], main.one_of("ask_again_say"))
        self.hear("another request")
        self.assertEqual(self.spoken[-1], "Heard another request")

    def test_standalone_dictation_finishes_after_restarts_and_a_garbled_pair(self):
        @contextmanager
        def assistant(debug, monitor=None, voice=None):
            dispatch = self.agent.handle_utterance

            def dictate(start):
                dispatch(start)
                for text in ("start over", "let me say that again", "garbled...", "word salad", "fresh text"):
                    self.patience.on_line_started(None)
                    dispatch(text)
                    self.assertEqual(self.errors, [])

            with patch.object(self.agent, "start_listening"), patch.object(self.agent, "handle_utterance", dictate):
                yield self.agent, self.patience, self.mic_muting.append

        with patch.object(main, "assistant", assistant):
            self.assertEqual(cli.transcribe("What text?", False), "fresh text")
        self.assertEqual(self.spoken, [
            "What text?", main.one_of("restart_ack_say"), "What text?",
            main.one_of("rephrase_ack_say"), "What text?", main.one_of("ask_again_say"),
        ])

    def test_blank_recognition_resumes_the_current_deadline(self):
        self.hear("Calypso")
        self.timers[-1].fire()
        self.patience.on_line_started(None)
        self.patience.on_line_completed(SimpleNamespace(line=SimpleNamespace(text=" ")))
        self.assertEqual(self.timers[-1].seconds, 7)
        self.timers[-1].fire()
        self.assertFalse(self.agent.is_active)

    def test_no_match_lets_you_try_again_without_another_wake_word(self):
        self.steps = [{"say": "Heard $speech"}]
        self.hear("Calypso", "unmatched request")
        self.assertEqual(self.spoken[-1], main.one_of("dont_know_say", "unmatched request"))
        self.assertTrue(self.agent.is_active)
        self.timers[-1].fire()
        self.assertEqual(self.spoken[-1], main.one_of("nudge_say"))
        self.hear("unmatched request")
        self.assertEqual(self.spoken[-1], main.one_of("dont_know_say", "unmatched request"))
        self.hear("another request")
        self.assertEqual(self.spoken[-1], "Heard another request")
        self.assertFalse(self.agent.is_active)

    def test_script_failure_ends_the_command(self):
        self.steps = [{"run": f"{shlex.quote(sys.executable)} -c 'raise SystemExit(23)'"}, {"say": "Done"}]
        with self.assertLogs("calypso", level="ERROR") as logged:
            self.hear("Calypso", "try it")
        self.assertIn("run step 1", logged.output[0])
        self.assertIn("23", logged.output[0])
        self.assertEqual(self.mic_muting, [True, False])
        self.assertNotIn("Done", self.spoken)
        self.assertFalse(self.agent.is_active)

    def test_continue_goes_on_only_when_the_answer_means_yes(self):
        self.steps = [
            {"continue_like": "Shall I?", "save_as": "answer", "say_if_yes": "On it: $answer.", "say_if_no": "$goodbye_say"},
            {"say": "Done"},
        ]
        self.hear("Calypso", "tidy up", "sure")
        self.assertEqual(self.jev.call_args.kwargs["state"], {"asked": "Shall I?", "said": "sure"})
        self.assertEqual(self.spoken[-2:], ["On it: sure.", "Done"])
        self.hear("Calypso", "tidy up", "not now")
        self.assertEqual(self.spoken[-1], main.one_of("goodbye_say"))
        self.assertEqual(self.spoken.count("Done"), 1)
        self.assertFalse(self.agent.is_active)

    def test_auth_required_asks_for_the_code_before_any_step(self):
        self.command["auth_required"] = True
        self.steps = [{"say": "The secret"}]
        self.hear("Calypso", "tell me", "Tango Delta 660")
        self.assertIs(self.jev.call_args.kwargs["questions"]["yes"], main.AUTH_CODE)
        self.assertEqual(self.spoken[-2:], [main.one_of("auth_code_request_say"), "The secret"])
        self.hear("Calypso", "tell me", "Tango Tango")
        self.assertEqual(self.spoken[-1], main.one_of("auth_code_rejected_say", "Tango Tango"))
        self.assertEqual(self.spoken.count("The secret"), 1)
        self.assertFalse(self.agent.is_active)

    def test_agent_steps_save_the_report_and_status_and_go_on(self):
        with TemporaryDirectory() as directory:
            agent = Path(directory) / "agents.py"
            agent.write_text(AGENT)
            self.enterContext(patch("main.AGENTS", agent))
            self.command |= {
                "model": "haiku", "effort": "low", "prompt": "tidy $place with $model", "agent_voice": "kokoro_bm_lewis"
            }
            self.steps = [
                {"ask": "Where?", "save_as": "place"},
                {"run_agent": "$prompt, exit $code", "save_as": "report", "status_as": "status"},
                {"say": "$status: $report"},
            ]
            for code, status in (("0", "done"), ("1", "not done"), ("2", "failed")):
                with self.subTest(status=status), patch.dict(os.environ, code=code):
                    with self.assertLogs("calypso", "ERROR") if status == "failed" else nullcontext():
                        self.hear("Calypso", "tidy up", "the desk")
                    self.assertEqual(self.spoken[-1], f"{status}: tidy the desk with haiku, exit {code} with low in kokoro_bm_lewis")
            self.assertEqual(self.mic_muting, [True, False] * 3)


# An agent command, as the config file writes it.
AGENT_COMMAND = """
[[agent_commands]]
description_like = "Tidy my desk."
model = "haiku"
prompt = "Tidy up $place."
steps = [{ ask = "Where?", save_as = "place" }, { run_agent = "$prompt", save_as = "report" }]
"""


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "calypso.toml"
        self.enterContext(patch.object(config, "PATH", self.path))

    def load(self, text):
        self.path.write_text(text)
        return config.load()

    def validate(self, commands=(), agent_commands=(), **settings):
        config.validate_commands(
            {"assistant": config.DEFAULTS | settings, "commands": list(commands), "agent_commands": list(agent_commands)}
        )

    def test_missing_settings_get_defaults_and_one_phrase_is_a_list_of_one(self):
        document = self.load('[assistant]\nask_again_say = "I heard $speech. Say it again?"\n' + AGENT_COMMAND)
        settings = document["assistant"]
        self.assertIn("let me say that again", settings["restart_like"])
        self.assertEqual(settings["ask_again_say"], ["I heard $speech. Say it again?"])
        self.assertEqual(config.one_of(settings, "ask_again_say", "noise"), "I heard noise. Say it again?")
        self.assertEqual(document["commands"], [])
        self.assertEqual(document["agent_commands"][0]["effort"], "high")
        self.assertEqual(document["agent_commands"][0]["agent_voice"], "kokoro_bm_lewis")

    def test_a_voice_sets_the_language_it_speaks(self):
        for voice, language in (
            ("kokoro_bf_isabella", "en-gb"), ("kokoro_bm_lewis", "en-gb"), ("kokoro_af_heart", "en-us"),
            ("kokoro_em_alex", "es-es"), ("kokoro_xx_nobody", None),
        ):
            with self.subTest(voice=voice):
                self.assertEqual(config.language_of(voice), language)

    def test_unknown_ambiguous_and_legacy_steps(self):
        ask = {"ask": "Where?", "save_as": "place"}
        for steps in ([], [{"ask": "Where?"}], [ask, ask], [{"say": "$later"}],
                      [{"say": "Hello", "run": "true"}], [ask | {"save_as": "speech"}],
                      [ask | {"save_as": "PATH"}], [ask | {"save_as": "goodbye_say"}],
                      [{"continue_like": "Go on?"}], [{"continue_like": "Go on?", "save_as": "a", "say_if": "OK"}],
                      [{"run": 'open "unbalanced'}]):
            with self.subTest(steps=steps), self.assertRaisesRegex(SystemExit, "command 1"):
                self.validate([{"description_like": "Trip", "steps": steps}])
        with self.assertRaisesRegex(SystemExit, "move command-level ack and run into steps"):
            self.validate([{"description": "Trip", "run": "true", "ack": "OK"}])
        with self.assertRaisesRegex(SystemExit, "rename description to description_like"):
            self.validate([{"description": "Trip", "steps": [{"say": "Hi"}]}])

    def test_agent_commands_and_authorization(self):
        steps = [
            {"continue_like": "Use $model for $prompt?", "save_as": "go", "say_if_no": "$goodbye_say, $go"},
            {"run_agent": "$prompt in $HOME", "save_as": "report", "status_as": "status"},
            {"say": "$status: $report"},
        ]
        agent = {"description_like": "Tidy", "model": "sonnet", "prompt": "Tidy $HOME", "steps": steps}
        self.validate(agent_commands=[agent | {"auth_required": True, "effort": "xhigh", "agent_voice": "kokoro_am_adam"}], auth_code_like="Tango six")
        for where, commands, agents, error in (
            ("command 1", [agent | {"steps": steps[1:2]}], [], "unknown key model"),
            ("command 1", [{"description_like": "Tidy", "steps": steps[1:2]}], [], "belong in \\[\\[agent_commands\\]\\]"),
            ("agent command 1", [], [agent | {"model": "claude-opus-5-5"}], "set model to haiku, sonnet or opus"),
            ("agent command 1", [], [agent | {"effort": "extreme"}], "set effort to low, medium, high, xhigh or max"),
            ("agent command 1", [], [agent | {"prompt": " "}], "provide the prompt"),
            ("agent command 1", [], [agent | {"agent_voice": "piper_en_GB-alan-low"}], "agent_voice is one of Moonshine's kokoro voices"),
            ("agent command 1", [], [agent | {"auth_required": True}], "set auth_code_like"),
            ("agent command 1", [], [agent | {"auth_required": "yes"}], "true or false"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(SystemExit, f"{where}.*{error}"):
                self.validate(commands, agents)

    def test_unknown_and_outdated_keys_say_what_to_do(self):
        for text, error in (
            ('user_name = "Carlos"\n', "move user_name under \\[assistant\\]"),
            ('[assistant]\ntrigger_like = "Hey Calypso"\n', "rename trigger_like to wakeup_like"),
            ('[assistant]\ntrigger_ack = ["Yes?"]\n', "rename trigger_ack to wakeup_ack_say"),
            ('[assistant]\nnudge = ["And...?"]\n', "rename nudge to nudge_say"),
            ('[assistant]\nassistant_language = "en-gb"\n', "\\[assistant\\]: unknown key assistant_language"),
            ('[assistant]\nassistant_voice = "piper_en_GB-alan-low"\n', "assistant_voice is one of Moonshine's kokoro voices"),
            ('[assistant]\nnudge_say = []\n', "nudge_say need at least one phrase"),
            ("[[comands]]\n", "calypso.toml: unknown key comands"),
            ('[[commands]]\ndescription_like = "x"\nauth_requred = true\nsteps = [{ say = "Hi" }]\n', "command 1: unknown key auth_requred"),
            (AGENT_COMMAND + 'agent_voice = "kokoro_xx_nobody"\n', "agent command 1: agent_voice is one of"),
            ("[assistant\n", "calypso.toml: Expected ']'"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(SystemExit, error):
                self.load(text)

    def test_doctor_finds_what_would_go_wrong_only_once_she_runs(self):
        self.path.write_text("""
[assistant]
user_language = "es"

[[commands]]
description_like = "Search the web."
steps = [{ ask = "What?", save_as = "query" }, { run = "commands/web_serch.py $qeury" }, { run = "commands/web_search.py $query" }]
""" + AGENT_COMMAND.replace("$place.", "$where."))
        # No claude on an empty PATH, and no key for Jev.
        with patch.dict(os.environ, PATH=str(self.directory)), redirect_stdout(io.StringIO()) as output:
            del os.environ["TYPESAFE_API_KEY"]
            self.assertEqual(config.doctor(), 1)
        self.assertEqual(output.getvalue().splitlines(), [
            "calypso.toml: TYPESAFE_API_KEY isn't set, and Jev needs it to judge what you say.",
            "calypso.toml: [assistant] user_language is es, and she works well only in English so far.",
            "calypso.toml: [assistant] assistant_voice speaks en-gb, and you speak es (user_language).",
            "calypso.toml: agent command 1: agent_voice speaks en-gb, and you speak es (user_language).",
            "calypso.toml: agent commands need Claude Code, and there's no claude command.",
            "calypso.toml: command 1, step 2: there's no program commands/web_serch.py.",
            "calypso.toml: command 1, step 2: nothing fills in $qeury. No step saves it, and it isn't an environment variable here.",
            "calypso.toml: agent command 1: prompt: nothing fills in $where. No step saves it, and it isn't an environment variable here.",
        ])
        self.path.write_text(AGENT_COMMAND)
        with patch.dict(os.environ, TYPESAFE_API_KEY="set"), patch("config.shutil.which", return_value="/bin/claude"):
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(config.doctor(), 0)
        self.assertEqual(output.getvalue(), "calypso.toml: no issues found.\n")

    def test_config_flag_names_the_file_for_her_and_the_programs_she_runs(self):
        work = self.directory / "work.toml"
        work.write_text('[[commands]]\ndescription_like = "Nothing."\nsteps = [{ run = "nothing-here.py" }]\n')
        result = subprocess.run(
            [sys.executable, "cli.py", "--config", work, "doctor"],
            cwd=Path(__file__).parent, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("work.toml: command 1, step 1: there's no program nothing-here.py.", result.stdout)
        # A relative path, made absolute: agents run in another folder.
        self.enterContext(contextlib.chdir(self.directory))
        with (
            patch.object(sys, "argv", ["calypso-cli", "--config", "work.toml", "doctor"]),
            patch.dict(os.environ), patch.object(config, "doctor", return_value=0), self.assertRaises(SystemExit),
        ):
            cli.main()
            self.assertEqual(os.environ["CALYPSO_CONFIG"], str(work.resolve()))
        self.assertEqual(config.PATH, work.resolve())


if __name__ == "__main__":
    unittest.main()
