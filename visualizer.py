"""A scrolling, two-channel terminal oscilloscope for Calypso's live audio."""

import math
import sys
import time
from collections import deque
from contextlib import contextmanager

import numpy as np
from moonshine_voice import MicTranscriber, TextToSpeech
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

WINDOW = 6  # Seconds shared by both traces.
BINS_PER_SECOND = 256
AQUA = "#55dfd0"
AMBER = "#ffba75"
GRID = "#526675"
BRAILLE = ((1, 2, 4, 64), (8, 16, 32, 128))
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
STATUS = {"Listening": ("●", AQUA), "Speaking": ("●", AMBER), "Replay complete": ("✓", AQUA)}


class Trace:
    def __init__(self):
        self.bins = deque(maxlen=(WINDOW + 2) * BINS_PER_SECOND * 2)
        self.caption = ""

    def set_caption(self, text):
        line = " ".join((text or "").split())
        self.caption = "".join(char for char in line if char.isprintable())

    def record(self, samples, rate, start):
        """Keep only signed extrema. The capture buffer is reusable after this call."""
        samples = np.asarray(samples).reshape(-1)
        if not len(samples):
            return
        stride = max(1, rate // BINS_PER_SECOND)
        edges = np.arange(0, len(samples), stride)
        times = start + edges / rate
        lows = np.minimum.reduceat(samples, edges)
        highs = np.maximum.reduceat(samples, edges)
        self.bins.extend(zip(times, lows, highs))

    def envelope(self, now, columns):
        low, high = np.zeros(columns), np.zeros(columns)
        # Snapshot the deque before doing any rendering on the refresh thread.
        bins = tuple(self.bins)
        peak = 0.0
        if bins and bins[-1][0] > now - WINDOW:
            times, lows, highs = np.asarray(bins).T
            ages = now - times
            visible = (ages >= 0) & (ages < WINDOW)
            x = columns - 1 - (ages[visible] * (columns / WINDOW)).astype(int)
            np.minimum.at(low, x, lows[visible])
            np.maximum.at(high, x, highs[visible])
            recent = visible & (ages < 0.16)
            peak = max(-lows[recent].min(initial=0), highs[recent].max(initial=0))
        return low, high, peak


class ScopeMic(MicTranscriber):
    """Tap the same input callback Moonshine opens, including its fallback sample rate."""

    def __init__(self, monitor):
        super().__init__()
        self.trace = monitor.user
        self.on_text(self.trace.set_caption)
        self.on_line(lambda line: self.trace.set_caption(line.text))

    def _open_input_stream(self, samplerate, callback):
        def capture(data, frames, timing, status):
            if self._should_listen and not self._muted and data is not None:
                self.trace.record(data, samplerate, time.monotonic() - frames / samplerate)
            callback(data, frames, timing, status)

        return super()._open_input_stream(samplerate, capture)


class PlaybackTap:
    """Observe the resampled blocks as Moonshine hands them to the output device."""

    def __init__(self, stream, rate, trace):
        self.stream = stream
        self.rate = rate
        self.trace = trace
        self.next_start = 0

    @property
    def latency(self):
        return self.stream.latency

    def write(self, block):
        result = self.stream.write(block)
        duration = len(block) / self.rate
        start = max(self.next_start, time.monotonic() + self.latency - duration)
        self.trace.record(block, self.rate, start)
        self.next_start = start + duration
        return result


class ScopeVoice(TextToSpeech):
    def __init__(self, monitor):
        super().__init__()
        self.monitor = monitor
        self.playback = None

    def _acquire_output_stream(self, sd, device, sample_rate):
        stream = super()._acquire_output_stream(sd, device, sample_rate)
        if self.playback is None or self.playback.stream is not stream:
            self.playback = PlaybackTap(stream, sample_rate, self.monitor.voice)
        return self.playback

    def say(self, text, **kwargs):
        self.monitor.voice.set_caption(text if isinstance(text, str) else " ".join(text))
        return super().say(text, **kwargs)

    def wait(self):
        with activity(self.monitor, "Preparing voice"):
            return super().wait()


@contextmanager
def activity(monitor, phase):
    if monitor is None:
        yield
        return
    # A silence-timer callback and the conversation can finish out of order.
    token = object()
    monitor.activities[token] = phase
    try:
        yield
    finally:
        del monitor.activities[token]


def waveform(low, high, rows, color):
    """Rasterize a signed envelope at two by four dots per terminal cell."""
    width = len(low) // 2
    middle = rows * 2
    # A square-root display scale brings out quiet consonants. The meter stays in dBFS.
    top = middle - np.rint(np.sqrt(high.clip(0, 1)) * middle).astype(int)
    bottom = middle + np.rint(np.sqrt((-low).clip(0, 1)) * (middle - 1)).astype(int)
    signal = (top < middle) | (bottom > middle)
    for row in range(rows):
        dots = np.zeros(width, dtype=np.uint8)
        for y in range(4):
            lit = signal & (top <= 4 * row + y) & (bottom >= 4 * row + y)
            dots |= lit[::2] * np.uint8(BRAILLE[0][y])
            dots |= lit[1::2] * np.uint8(BRAILLE[1][y])
        cells = []
        for x, mask in enumerate(dots):
            if mask:
                cells.append(chr(0x2800 + int(mask)))
            elif x in (width // 3, width * 2 // 3):
                cells.append("┼" if row == middle // 4 else "┊")
            else:
                cells.append("·" if row == middle // 4 and x % 2 == 0 else " ")
        line = Text("".join(cells), style=GRID, no_wrap=True)
        line.highlight_regex(r"[\u2801-\u28ff]+", style=color)
        line.stylize("dim", 0, width // 3)
        yield line


def align_ends(left, right, width):
    left.truncate(max(0, width - right.cell_len - 1), overflow="ellipsis")
    left.pad_right(max(0, width - left.cell_len - right.cell_len))
    return left + right


class VoiceMonitor:
    def __init__(self, name, title="VOICE MONITOR"):
        self.name = name
        self.title = title
        self.user = Trace()
        self.voice = Trace()
        self.idle_phase = "Loading"
        self.activities = {}
        self.started = time.monotonic()
        self.live = None

    @property
    def phase(self):
        return next(reversed(self.activities.copy().values()), self.idle_phase)

    def show(self, console, *, transient=True):
        self.live = Live(
            self, console=console, refresh_per_second=15, transient=transient,
            redirect_stdout=sys.stdout.isatty(), redirect_stderr=sys.stderr.isatty(),
        )
        self.live.start(refresh=True)

    @contextmanager
    def command_output(self):
        """Shell commands inherit the actual terminal and may draw their own UI."""
        if self.live is None:
            yield
            return
        console = self.live.console
        self.live.stop()
        console.print(Text("◆  Running command", style="bright_magenta"))
        try:
            yield
        finally:
            self.show(console)

    def __rich_console__(self, console, options):
        width = max(1, options.max_width - 4)  # Panel border and padding.
        rows = 5 if options.max_height >= 28 else 3 if options.max_height >= 17 else 1
        compact = options.max_height < 12
        now = time.monotonic()
        elapsed = int(now - self.started)
        phase = self.phase
        if phase == "Preparing voice" and self.voice.bins and self.voice.bins[-1][0] > now - 0.10:
            phase = "Speaking"
        glyph, phase_color = STATUS.get(phase, (SPINNER[int(now * 8) % len(SPINNER)], "bright_magenta"))
        status = Text(glyph + "  " + phase.upper(), style=phase_color)
        clock = Text(f"{elapsed // 60:02}:{elapsed % 60:02}", style=GRID)
        lines = [align_ends(status, clock, width)]
        for trace, label, source, color in (
            (self.user, "YOU", "MIC IN", AQUA),
            (self.voice, self.name.upper(), "VOICE OUT", AMBER),
        ):
            low, high, peak = trace.envelope(now, 2 * width)
            db = 20 * math.log10(peak) if peak > 0.00001 else -math.inf
            meter = Text()
            if width >= 38:
                bars = round(10 * max(0, min(1, (db + 60) / 60)))
                meter.append("━" * bars, color)
                meter.append("─" * (10 - bars) + "  ", GRID)
            level = f"{db:.0f}" if math.isfinite(db) else "−∞"
            meter.append(f"{level:>3} dBFS", color)
            title = Text(label, style=f"bold {color}")
            if width >= 32:
                title.append("  /  " + source, GRID)
            lines.append(align_ends(title, meter, width))
            lines.extend(waveform(low, high, rows, color))
            if not compact:
                caption = "› " + trace.caption if trace.caption else " "
                lines.append(Text(caption, style="italic", no_wrap=True, overflow="ellipsis"))
                if trace is self.user:
                    lines.append(Text("─" * width, style=GRID))
        scale = Text(f"−{WINDOW} s", style=GRID)
        if width >= 38:
            for tick in (1, 2):
                scale.pad_right(width * tick // 3 - scale.cell_len)
                scale.append(f"−{WINDOW - tick * WINDOW // 3} s")
        lines.append(align_ends(scale, Text("now ▸", style=GRID), width))
        heading = Text("◉  CALYPSO", style="bold default")
        if width >= 35:
            heading.append("  /  " + self.title, "default")
        yield Panel(Group(*lines), title=heading, title_align="left", border_style=GRID)


@contextmanager
def voice_monitor(name, enabled=True, *, file=None, replay=False):
    stream = sys.stdout if file is None else file
    console = Console(file=stream, highlight=False)
    if not enabled or not stream.isatty() or not console.is_interactive:
        yield None
        return
    try:
        "⢾◉━".encode(console.encoding)
    except UnicodeEncodeError:
        yield None
        return
    monitor = VoiceMonitor(name, "SCRIPTED REPLAY" if replay else "VOICE MONITOR")
    monitor.show(console, transient=not replay)
    try:
        yield monitor
    finally:
        monitor.live.stop()
