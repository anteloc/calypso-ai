# Calypso turn-completion benchmark

The [measured results](RESULTS.md) compare acting on Moonshine's first final line with passing the same stream of final lines through Calypso's completion gate.

## Reproduce the results

From the repository root, recompute the tables from the saved decisions with the project environment. This offline step only uses NumPy.

```sh
.venv/bin/python benchmarks/turn_gate/score.py
```

For a new measurement, use the repository's English configuration and set `TYPESAFE_API_KEY` as for Calypso. Run these commands from the repository root. The optional libraries decode the benchmark audio and Parquet files. The ASR stage downloads about 590 MB of English recordings to the local cache.

```sh
uv sync --frozen
uv pip install --python .venv/bin/python --target .cache/turn-benchmark/deps --no-deps pyarrow==21.0.0 scipy==1.16.3
export PYTHONPATH=".cache/turn-benchmark/deps${PYTHONPATH:+:$PYTHONPATH}"
output=.cache/turn-benchmark/new-run
.venv/bin/python benchmarks/turn_gate/run.py asr --out "$output" --smoke
.venv/bin/python benchmarks/turn_gate/run.py gate --out "$output" --smoke
.venv/bin/python benchmarks/turn_gate/score.py --out "$output" --smoke
.venv/bin/python benchmarks/turn_gate/run.py asr --out "$output"
.venv/bin/python benchmarks/turn_gate/run.py gate --out "$output"
.venv/bin/python benchmarks/turn_gate/run.py completion-only --out "$output"
.venv/bin/python benchmarks/turn_gate/score.py --out "$output"
```

Capture and judging checkpoint each completed turn. Run the same command to resume. Choose a fresh output directory for an independent measurement. The gate stage calls the live TypeSafe service and records the model version returned on each request. Latency and model decisions can vary across runs.

## What is measured

- **One comparison per reference turn.** Each policy gets a fresh buffer and the same naturally emitted Moonshine lines. Moonshine accepts the first nonempty final line. Jev uses the application's `judge()` with the original prompt when available, the latest line, and accumulated text. The replay applies the production finish, quit, rephrase, restart and coherence decisions. It models the silence deadline and omits spoken recovery prompts, wake detection and command execution.
- **Scoring.** Compare the audio endpoint of the first accepted line with the start of the labeled final silence. Allow 150 ms for VAD and annotation alignment. A response based on earlier audio stays premature even if Jev returns after the speaker resumes. A completed turn with no accepted line is missed. An unfinished clip on which the policy stays open is held. Exclude the one scripted turn labeled ambiguous from strict rates and record its outcome separately.
- **Timing.** Stream 1,024 samples per block at 16 kHz, with the application's default 0.5 s transcription update interval. Use a virtual capture clock and measured processing times so audio is always available on schedule. Include measured ASR processing and synchronous Jev service time. Keep decisions serial within a turn. Retain the supplied trailing silence and discard final lines forced by stopping the stream. Latency runs from the acoustic endpoint to acceptance, on the same correctly captured turns for both policies.
- **Uncertainty.** Resample paired turns 10,000 times, preserving cohort mix and the fixed complete/unfinished split for short replies. Resample whole scripted scenarios and shared source conversation IDs when available. The intervals quantify uncertainty in the sampled examples. Measuring microphone capture, playback and speaker reactions to nudges would require live sessions. The gate was queried once for each evaluated fragment.

## Inputs and outputs

The real-speech sample uses the English validation split at revision `ae834af9e9bddf73d1f550c190aaeb99bf31f523`, selected from sorted IDs with seed `20261202`. It contains 100 general turns, 100 accented-English turns, and 100 short replies, including 50 clipped at a hesitation. The preceding assistant message supplies the context for the reply. A missing prompt becomes empty dictation context. Jev receives the ASR text available at the time and the prompt. Source audio, pause annotations and conversation context are from LiveKit under CC BY 4.0. [LiveKit EoT Benchmark data](https://huggingface.co/datasets/livekit/eot-bench-data)

The scripted set uses the Calypso FMR holdout at commit `04dae9ddc94f52c85ad0040627e6e1ed55c8542c`. Render each spoken fragment with Kokoro George, trim edge silence and insert the specified pause. Split its three two-turn scenarios at the reference turn boundary. Each turn uses the opening-request path because these scripts supply no preceding assistant question. The recognizer transcribes the synthesized waveform in both conditions. Both nonverbal events use a duration-matched excerpt of the same cough from Fratz, including the scripted throat-clear. [Holdout scripts](holdout.jsonl) · [ESC-50 attribution](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE) · [Fratz recording](https://freesound.org/people/Fratz/sounds/19111/)

| File in `results/` | Contents |
|---|---|
| `run.json` | ASR model build, package versions, machine platform, seed, threshold and application hashes |
| `asr.jsonl` | Selected IDs, reference pauses, context and timestamped ASR events for both conditions |
| `decisions.jsonl` | Live Jev actions, probabilities, service times, token counts and model identifiers |
| `completion-only.jsonl` | Decisions using only the completion threshold, with reused and new responses identified |
| `scores.jsonl` | Paired first-decision outcomes and latency per turn |
| `summary.json` | Cohort counts, improvements, confidence intervals and latency quantiles |
