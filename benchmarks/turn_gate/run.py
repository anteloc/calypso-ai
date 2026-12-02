"""Capture streaming ASR or replay it through the production completion gate."""
import argparse
import hashlib
import itertools
import json
import platform
import sys
import time
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

from corpus import HERE, RATE, REVISION, SEED, SMOKE, VOICE, recordings, scripted

ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))


def write_jsonl(path, row):
    with path.open("a") as out:
        print(json.dumps(row, ensure_ascii=False), file=out)


def rows(path):
    if path.exists():
        for line in path.read_text().splitlines():
            yield json.loads(line)


def capture(mic, pcm):
    from moonshine_voice.transcriber import Error, LineCompleted, LineStarted

    events, errors = [], []
    def listen(event):
        if isinstance(event, Error):
            errors.append(event.error)
        elif isinstance(event, (LineStarted, LineCompleted)):
            line = event.line
            item = dict(kind="start" if isinstance(event, LineStarted) else "line",
                        at=round(available + time.perf_counter() - block_start, 5))
            if item["kind"] == "line":
                item.update(text=line.text.strip(), start=round(line.start_time, 5),
                            end=round(line.start_time + line.duration, 5))
            events.append(item)

    # A fresh stream resets the audio clock as well as native VAD state.
    with mic.transcriber.create_stream() as stream:
        stream.add_listener(listen)
        stream.start()
        ready = 0.
        for start in range(0, len(pcm), 1024):
            chunk = pcm[start:start + 1024]
            available = max(ready, (start + len(chunk)) / RATE)
            block_start = time.perf_counter()
            stream.add_audio(chunk, RATE)
            ready = available + time.perf_counter() - block_start
        stream.remove_all_listeners()  # stop() forces a final line, unlike a person pausing.
        stream.stop()
    if errors:
        raise errors[0]
    return events


def capture_all(args):
    import main
    from moonshine_voice import MicTranscriber

    path = args.out / "asr.jsonl"
    done = {r["id"] for r in rows(path)}
    with MicTranscriber().language(main.SETTINGS["user_language"]) as mic:
        mic.load()
        meta = dict(dataset_revision=REVISION, seed=SEED, voice=VOICE, block_size=1024, sample_rate=RATE,
                    model="/".join(Path(mic.transcriber._model_path).parts[-2:]),
                    architecture=mic.transcriber._model_arch.name, platform=platform.platform(),
                    python=platform.python_version(), threshold=main.JEV_THRESHOLD,
                    packages={k: version(k) for k in ("typesafe-sdk", "moonshine-voice", "numpy", "scipy", "pyarrow")},
                    sha256={k: hashlib.sha256((ROOT / k).read_bytes()).hexdigest()
                            for k in ("main.py", "calypso.toml", "benchmarks/turn_gate/holdout.jsonl")})
        meta_path = args.out / "run.json"
        if meta_path.exists() and json.loads(meta_path.read_text()) != meta:
            raise ValueError("Run configuration changed. Use a fresh output directory.")
        meta_path.write_text(json.dumps(meta, indent=2) + "\n")
        clips = scripted(args.cache, args.smoke)
        if not args.smoke:
            clips = itertools.chain(clips, recordings(args.cache))
        for case, pcm in clips:
            if case["id"] in done:
                continue
            write_jsonl(path, case | {"events": capture(mic, pcm)})
            done.add(case["id"])
            if len(done) % 25 == 0 or args.smoke:
                print(f"Captured {len(done)} turns", flush=True)


def evaluate(case, judge):
    import main

    decisions = []
    earlier = ""
    ready = 0.
    deadline = main.NUDGE_AFTER + main.GIVE_UP_AFTER
    for i, event in enumerate(case["events"]):
        now = max(ready, event["at"])
        if deadline is not None and now > deadline:
            return decisions, "timeout"
        if event["kind"] == "start":
            deadline = None
            continue
        if not event["text"]:
            deadline = now + main.NUDGE_AFTER + main.GIVE_UP_AFTER
            continue
        latest = event["text"]
        said = f"{earlier} {latest}" if earlier else latest
        state = dict(latest=latest, said=said)
        if earlier:
            state["earlier"] = earlier
        if case["prompt"] is not None:
            state["asked"] = case["prompt"]
        decision = judge(i, state)
        ready = now + decision["seconds"]
        decisions.append(decision | {"event": i, "at": round(ready, 5)})
        action = decision["action"]
        if action in ("finished", "quit"):
            return decisions, action
        earlier = said if action == "continue" else ""
        deadline = ready + main.NUDGE_AFTER + main.GIVE_UP_AFTER
    return decisions, "no_finish"


def completion_only_judge(case, production, judge, threshold):
    # Reuse the very same probability if the event and the buffered text match.
    # A production reset can change the input to the next call.
    previous = ""
    recorded = {}
    for call in production["calls"]:
        i = call["event"]
        recorded[i] = previous, call
        text = case["events"][i]["text"]
        said = f"{previous} {text}" if previous else text
        previous = said if call["action"] == "continue" else ""

    def completion(i, state):
        if i in recorded and recorded[i][0] == state.get("earlier", ""):
            response = recorded[i][1]
            source = "production"
        else:
            response = judge(i, state)
            source = "new_call"
        action = "finished" if response["finished"] > threshold else "continue"
        return response | {"action": action, "source": source}

    return completion


def run_gate(args):
    import main

    asr = args.out / "asr.jsonl"
    if not asr.exists():
        raise ValueError("Capture ASR before running the gate")
    meta = json.loads((args.out / "run.json").read_text())
    for path in ("main.py", "calypso.toml"):
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != meta["sha256"][path]:
            raise ValueError(f"{path} changed since capture. Use a fresh output directory.")
    production_path = args.out / "decisions.jsonl"
    isolate = args.stage == "completion-only"
    production = {r["id"]: r for r in rows(production_path)} if isolate else {}
    path = args.out / "completion-only.jsonl" if isolate else production_path
    done = {r["id"] for r in rows(path)}
    system_one = main.jev.system_one
    details = {}
    def measured_call(**kwargs):
        response = system_one(**kwargs)
        details.update(model=response.model, finished=response.nouls["finished"].noul,
                       input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens)
        return response

    def judge(_event, state):
        started = time.perf_counter()
        action, _ = main.judge(state)
        return dict(action=action, seconds=round(time.perf_counter() - started, 5), **details)

    with patch.object(main.jev, "system_one", measured_call):
        for case in rows(asr):
            if case["id"] in done or (args.smoke and case["id"] not in SMOKE):
                continue
            policy = judge
            if isolate:
                policy = completion_only_judge(case, production[case["id"]], judge, main.JEV_THRESHOLD)
            decisions, end = evaluate(case, policy)
            write_jsonl(path, dict(id=case["id"], calls=decisions, end=end))
            done.add(case["id"])
            if len(done) % 25 == 0 or args.smoke:
                print(f"Judged {len(done)} turns", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("asr", "gate", "completion-only"))
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache/turn-benchmark")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    (capture_all if args.stage == "asr" else run_gate)(args)
