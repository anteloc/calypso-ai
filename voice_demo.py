"""Replay a scripted clipboard conversation in the terminal with uv run voice_demo.py."""

import argparse
import time
import wave
from contextlib import ExitStack
from pathlib import Path

import numpy as np

from visualizer import PlaybackTap, activity, voice_monitor

CLIPS = Path(__file__).with_name("demo")
# Both parts are recorded Kokoro voices, George for the user and Isabella for Calypso.
TURNS = (
    ("request", "You", "Copy a note to my clipboard."),
    ("question", "Calypso", "What text would you like to copy?"),
    ("note", "You", "Meet me at the lighthouse at nine."),
    ("reply", "Calypso", "Copied. You can paste it now."),
)


def play_clip(clip, trace, output):
    with wave.open(str(CLIPS / f"{clip}.wav"), "rb") as wav:
        source_rate = wav.getframerate()
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        samples = pcm.astype("float32") / 32768
    duration = len(samples) / source_rate
    if output is None:
        if trace:
            trace.record(samples, source_rate, time.monotonic())
        time.sleep(duration)
        return

    # Some output devices accept only their native sample rate.
    rate = int(output.samplerate)
    positions = np.arange(round(duration * rate)) * (source_rate / rate)
    samples = np.interp(positions, np.arange(len(samples)), samples).astype("float32")
    player = PlaybackTap(output, rate, trace) if trace else output
    block = max(1, rate // 50)
    for offset in range(0, len(samples), block):
        player.write(samples[offset:offset + block])
    time.sleep(output.latency)


def replay(silent=False):
    print("Calypso  /  Scripted voice demo     ·     Ctrl+C to stop", flush=True)
    with ExitStack() as stack:
        monitor = stack.enter_context(voice_monitor("Calypso", replay=True))
        if monitor:
            monitor.idle_phase = "Listening"
        output = None
        if not silent:
            try:
                import sounddevice as sd
                output = stack.enter_context(sd.OutputStream(channels=1, dtype="float32"))
            except Exception as error:  # A replay still works when PortAudio or the device is unavailable.
                print(f"Playing the visual replay without audio ({error}).")

        for clip, speaker, text in TURNS:
            is_user = speaker == "You"
            print(f"{speaker}: {text}", flush=True)
            with activity(monitor, "Listening" if is_user else "Speaking"):
                trace = None
                if monitor:
                    trace = monitor.user if is_user else monitor.voice
                    trace.set_caption(text)
                play_clip(clip, trace, output)
            if is_user:
                with activity(monitor, "Thinking"):
                    time.sleep(0.6)
            else:
                time.sleep(0.3)
        if monitor:
            monitor.idle_phase = "Replay complete"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--silent", action="store_true", help="show the replay without opening an audio device")
    try:
        replay(parser.parse_args().silent)
    except KeyboardInterrupt:
        raise SystemExit(130) from None
