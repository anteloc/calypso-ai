"""Audio and terminal regression tests that need no devices or models."""

import io
import os
import sys
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

import numpy as np
from moonshine_voice import MicTranscriber, TextToSpeech
from rich.console import Console

from visualizer import ScopeMic, ScopeVoice, VoiceMonitor, WINDOW, voice_monitor
import voice_chat


class VisualizerTests(unittest.TestCase):
    def setUp(self):
        self.monitor = VoiceMonitor("Calypso")

    def test_debug_uses_plain_text_even_with_an_interactive_terminal(self):
        with patch.dict(os.environ, TYPESAFE_API_KEY="offline-test"):
            import main
            import cli

        class Terminal(io.StringIO):
            def isatty(self):
                return True

        agent = Mock()
        with (
            redirect_stdout(Terminal()) as out, redirect_stderr(Terminal()) as err,
            patch.object(main, "assistant", return_value=nullcontext((agent, None, None))) as audio,
            patch("main.time.sleep", side_effect=KeyboardInterrupt),
            patch.object(main.jev, "close"),
        ):
            main.run_assistant(debug=True)
            audio.assert_called_once_with(True, None)
            agent.on_heard.call_args.args[0]("Testing")
            self.assertIn("You: Testing", out.getvalue())
            for command in ("say", "transcribe"):
                with patch.object(sys, "argv", ["calypso-cli", "--debug", command, "--visualizer", "hello"]):
                    with patch.object(cli, command, return_value="dictated") as run:
                        cli.main()
                        self.assertIsNone(run.call_args.args[-1])
            self.assertNotIn("\x1b", out.getvalue() + err.getvalue())

    def test_mic_taps_the_original_callback_and_honours_both_mute_paths(self):
        mic = ScopeMic(self.monitor)
        original = Mock()
        with patch.object(MicTranscriber, "_open_input_stream", side_effect=lambda rate, cb: cb):
            callback = mic._open_input_stream(48000, original)
        block = np.linspace(-0.8, 0.4, 960, dtype="float32").reshape(-1, 1)
        args = (block, len(block), None, None)
        callback(*args)  # Capture has not started.
        mic._should_listen = True
        mic.mute(True)
        callback(*args)  # Configured command is running.
        self.assertFalse(self.monitor.user.bins)
        mic.mute(False)
        with patch("visualizer.time.monotonic", return_value=10):
            callback(*args)
        self.assertEqual(original.call_count, 3)
        self.assertIs(original.call_args.args[0], block)
        block.fill(0)  # PortAudio may immediately reuse it.
        low, high, peak = self.monitor.user.envelope(10, 80)
        self.assertAlmostEqual(low.min(), -0.8)
        self.assertAlmostEqual(high.max(), 0.4)
        self.assertAlmostEqual(peak, 0.8)
        self.assertFalse(self.monitor.voice.bins)

    def test_output_follows_successful_writes_at_the_device_rate(self):
        stream = Mock(latency=0.040)
        voice = ScopeVoice(self.monitor)
        block = np.full(960, 0.5, dtype="float32")
        with patch.object(TextToSpeech, "_acquire_output_stream", return_value=stream):
            tap = voice._acquire_output_stream(None, 1, 48000)
        with patch("visualizer.time.monotonic", return_value=10):
            tap.write(block)
            tap.write(-block)
            stream.write.side_effect = OSError("device disconnected")
            with self.assertRaises(OSError):
                tap.write(np.ones_like(block))
        self.assertIs(stream.write.call_args_list[0].args[0], block)
        self.assertEqual(self.monitor.voice.envelope(10, 100)[2], 0)
        low, high, peak = self.monitor.voice.envelope(10.061, 100)
        self.assertEqual((low.min(), high.max(), peak), (-0.5, 0.5, 0.5))
        self.assertFalse(self.monitor.user.bins)
        self.assertFalse(self.monitor.voice.envelope(11 + WINDOW, 100)[1].any())

    def test_both_lanes_fit_short_terminals_and_redirects_stay_plain(self):
        for width, height in ((100, 30), (42, 16), (27, 9)):
            with self.subTest(width=width, height=height):
                out = io.StringIO()
                console = Console(file=out, width=width, height=height)
                console.print(self.monitor)
                lines = out.getvalue().splitlines()
                self.assertIn("YOU", out.getvalue())
                self.assertIn("CALYPSO", out.getvalue().split("YOU", 1)[1])
                self.assertLessEqual(len(lines), height)
                self.assertTrue(all(len(line) <= width for line in lines))

        out = io.StringIO()
        with patch.dict(os.environ, FORCE_COLOR="1"), voice_monitor("Calypso", file=out) as monitor:
            self.assertIsNone(monitor)
        self.assertEqual(out.getvalue(), "")

    def test_chat_keeps_one_monitor_and_agent_session_across_turns(self):
        with patch.dict(os.environ, TYPESAFE_API_KEY="offline-test"):
            import cli
        turns = []

        def reply(text, thread, model):
            turns.append((text, thread, self.monitor.phase))
            return "session", "It costs $3."

        with (
            patch.object(cli, "transcribe", side_effect=["First", "Second", "End voice chat."]) as hear,
            patch.object(cli, "say") as say,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(voice_chat.converse("Codex", reply, None, self.monitor), 0)
        self.assertEqual(turns, [("First", None, "Thinking"), ("Second", "session", "Thinking")])
        self.assertTrue(all(call.args[-1] is self.monitor for call in hear.call_args_list))
        self.assertEqual([call.args for call in say.call_args_list], [("It costs $$3.", self.monitor)] * 2)
