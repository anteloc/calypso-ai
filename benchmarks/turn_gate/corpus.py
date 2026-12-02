"""Reconstruct the two labeled corpora. Only MicTranscriber receives the audio."""
import io
import json
import math
import random
import urllib.request
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

HERE = Path(__file__).resolve().parent
REVISION = "ae834af9e9bddf73d1f550c190aaeb99bf31f523"
SEED = 20261202
RATE = 16000
VOICE = "kokoro_bm_george"
ESC_REVISION = "33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6"
SMOKE = {"h-complete-calendar", "h-search-with", "h-trail-off-the"}


def fetch(target, url):
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        urllib.request.urlretrieve(url, part)
        part.replace(target)
    return target


def samples(source):
    rate, pcm = wavfile.read(source)
    if pcm.ndim != 1:
        raise ValueError("Expected mono audio")
    if pcm.dtype.kind == "i":
        pcm = pcm.astype(np.float32) / float(-np.iinfo(pcm.dtype).min)
    return at_16k(pcm, rate)


def at_16k(pcm, rate):
    pcm = np.asarray(pcm, dtype=np.float32)
    gcd = math.gcd(RATE, rate)
    return resample_poly(pcm, RATE // gcd, rate // gcd) if rate != RATE else pcm


def recordings(cache):
    import pyarrow.parquet as pq

    paths = []
    strata = {}
    for shard in ("00000", "00001"):
        name = f"validation-{shard}-of-00002.parquet"
        url = f"https://huggingface.co/datasets/livekit/eot-bench-data/resolve/{REVISION}/data/en/{name}"
        path = fetch(cache / f"{shard}.parquet", url)
        paths.append(path)
        for row in pq.read_table(path, columns=["id", "cohort", "silence_spans"]).to_pylist():
            cohort = row["cohort"]
            stratum = cohort if cohort != "short_turns" else cohort + "_" + row["silence_spans"][-1]["label"]
            strata.setdefault(stratum, []).append(row["id"])
    rng = random.Random(SEED)
    selected = set()
    for stratum, ids in sorted(strata.items()):
        selected.update(rng.sample(sorted(ids), 50 if stratum.startswith("short_turns") else 100))
    assert len(selected) == 300
    for path in paths:
        for batch in pq.ParquetFile(path).iter_batches(batch_size=12):
            for row in batch.to_pylist():
                if row["id"] not in selected:
                    continue
                spans = row["silence_spans"]
                prompt = next((m["content"] for m in reversed(row["messages"]) if m["role"] == "assistant"), "")
                clip = samples(io.BytesIO(row["audio"]["bytes"]))
                yield dict(id=row["id"], group=row["cohort"], prompt=prompt or "",
                           cluster=row["id"].split("__user_turn")[0], spans=spans,
                           duration=len(clip) / RATE), clip


def noise_clip(cache, seconds):
    name = "1-19111-A-24.wav"
    url = f"https://raw.githubusercontent.com/karolpiczak/ESC-50/{ESC_REVISION}/audio/{name}"
    pcm = samples(fetch(cache / name, url))
    size = round(seconds * RATE)
    energy = np.cumsum(np.r_[0., pcm.astype(float) ** 2])
    start = int(np.argmax(energy[size:] - energy[:-size]))
    return .25 * pcm[start:start + size] / np.max(np.abs(pcm[start:start + size]))


def scripted(cache, smoke=False):
    import main

    with main.configured_voice(voice=VOICE) as voice:
        voice.load()
        for line in (HERE / "holdout.jsonl").read_text().splitlines():
            case = json.loads(line)
            if smoke and case["id"] not in SMOKE:
                continue
            # A second independently labeled turn starts at the next spoken phrase.
            turns = [[]]
            for piece in case["speech"]:
                if "say" in piece and any(s.get("eos") is True for s in turns[-1]):
                    turns.append([])
                turns[-1].append(piece)
            for i, turn in enumerate(turns):
                chunks, spans = [], []
                cursor = 0
                for piece in turn:
                    if "say" in piece:
                        pcm, rate = voice.synthesize(piece["say"])
                        pcm = at_16k(pcm, rate)
                        active = np.flatnonzero(np.abs(pcm) >= .005)
                        pcm = pcm[active[0]:active[-1] + 1]
                    else:
                        pcm = noise_clip(cache, piece["noise"])
                    cursor += len(pcm)
                    pause = np.zeros(round(piece["pause"] * RATE), dtype=np.float32)
                    if "say" in piece:
                        label = piece.get("eos")
                        spans.append(dict(start=cursor / RATE, end=(cursor + len(pause)) / RATE,
                                          label="eot" if label is True else "either" if label == "either" else "hold"))
                    chunks.extend([pcm, pause])
                    cursor += len(pause)
                yield dict(id=case["id"] if not i else f"{case['id']}-{i+1}", group="scripted",
                           cluster=case["id"], prompt=None, spans=spans, duration=cursor / RATE), np.concatenate(chunks)
