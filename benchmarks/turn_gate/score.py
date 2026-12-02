"""Rescore saved event traces and paired endpoint decisions without an API key."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SEED = 20261202
TOLERANCE = .15  # Seconds allowed for annotation / VAD alignment at the final words.


def outcome(case, event, at, tolerance=TOLERANCE):
    true_end = next((s["start"] for s in case["spans"] if s["label"] == "eot"), None)
    if event is None:
        return ("held" if true_end is None else "missed"), None
    if true_end is not None and event["end"] >= true_end - tolerance:
        return "correct", round((at - true_end) * 1000, 2)
    for span in case["spans"]:
        if span["label"] == "either" and span["start"] - tolerance <= event["end"] <= span["end"]:
            return "allowed", None
    return "early", None


def paired(case, trace, tolerance=TOLERANCE):
    first = next((e for e in case["events"] if e["kind"] == "line" and e["text"]), None)
    call = next((c for c in trace["calls"] if c["action"] == "finished"), None)
    accepted = case["events"][call["event"]] if call else None
    moon, moon_ms = outcome(case, first, first["at"] if first else None, tolerance)
    gate, gate_ms = outcome(case, accepted, call["at"] if call else None, tolerance)
    if gate == "held" and trace["end"] == "quit":
        gate = "quit"
    return dict(id=case["id"], group=case["group"], cluster=case["cluster"],
                complete=any(s["label"] == "eot" for s in case["spans"]),
                ambiguous=any(s["label"] == "either" for s in case["spans"]),
                moon=moon, gate=gate, moon_ms=moon_ms, gate_ms=gate_ms)


def success(outcome):
    return outcome in ("correct", "held")


def bootstrap(rows):
    # Resample whole scenarios or source conversations where IDs are available.
    # Preserve the planned cohort mix, including the two short-reply strata.
    strata = defaultdict(lambda: defaultdict(list))
    for r in rows:
        key = (r["group"], r["complete"] if r["group"] == "short_turns" else None)
        cluster = strata[key][r["cluster"]]
        cluster.append(int(success(r["gate"])) - int(success(r["moon"])))
    rng = np.random.default_rng(SEED)
    effect = np.zeros(10000)
    for clusters in strata.values():
        summed = np.array([sum(c) for c in clusters.values()])
        sizes = np.array([len(c) for c in clusters.values()])
        draws = rng.integers(len(sizes), size=(len(effect), len(sizes)))
        sampled_mean = summed[draws].sum(axis=1) / sizes[draws].sum(axis=1)
        effect += sampled_mean * sizes.sum() / len(rows)
    return np.percentile(100 * effect, [2.5, 97.5]).round(2).tolist()


def summarize(rows):
    definite = [r for r in rows if not r["ambiguous"]]
    complete = [r for r in definite if r["complete"]]
    joint = [r for r in definite if r["moon"] == r["gate"] == "correct"]
    result = dict(n=len(definite), completed=len(complete), ambiguous=[r for r in rows if r["ambiguous"]])
    result["endpoint_metrics"] = {}
    for arm in ("moon", "gate"):
        counts = Counter(r[arm] for r in definite)
        result[arm] = dict(counts)
        correct = counts["correct"]
        accepted = correct + counts["early"]
        result["endpoint_metrics"][arm] = {
            "precision": correct / accepted if accepted else None,
            "recall": correct / len(complete),
            "f1": 2 * correct / (accepted + len(complete)),
        }
    for name, subset in [("all", definite), ("completed", complete)]:
        gained = sum(success(r["gate"]) and not success(r["moon"]) for r in subset)
        lost = sum(success(r["moon"]) and not success(r["gate"]) for r in subset)
        result[name + "_effect"] = dict(gained=gained, lost=lost, pp=round(100*(gained-lost)/len(subset), 2),
                                       ci95=bootstrap(subset))
    result["rescued_early_completed"] = sum(r["moon"] == "early" and r["gate"] == "correct" for r in complete)
    result["joint_correct"] = len(joint)
    if joint:
        moon, gate = [np.array([r[arm + "_ms"] for r in joint]) for arm in ("moon", "gate")]
        result["latency_ms_p50_p95"] = {k: np.percentile(arr, [50, 95]).round(1).tolist()
                                        for k, arr in [("moon", moon), ("gate", gate), ("paired_added", gate-moon)]}
    return result


def read_by_id(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    result = {r["id"]: r for r in rows}
    assert len(result) == len(rows), f"Duplicate IDs in {path}"
    return result


def score(out, smoke):
    asr = read_by_id(out / "asr.jsonl")
    decisions = read_by_id(out / "decisions.jsonl")
    if smoke:
        for i in ("h-complete-calendar", "h-search-with", "h-trail-off-the"):
            r = paired(asr[i], decisions[i])
            print(i, r["moon"], r["gate"])
        # Test scoring itself independently from the models' variable behavior.
        clean = asr["h-complete-calendar"]
        end = clean["spans"][-1]["start"]
        assert outcome(clean, {"end": end}, end)[0] == "correct"
        assert outcome(clean, None, None)[0] == "missed"
        assert outcome(asr["h-search-with"], {"end": 2.0}, 9.0)[0] == "early"
        assert outcome(asr["h-trail-off-the"], None, None)[0] == "held"
        return
    assert asr.keys() == decisions.keys()
    rows = [paired(case, decisions[i]) for i, case in asr.items()]
    assert Counter(r["group"] for r in rows) == {"general": 100, "accented": 100, "short_turns": 100, "scripted": 33}
    assert sum(r["complete"] for r in rows if r["group"] == "short_turns") == 50
    groups = {k: [r for r in rows if r["group"] == k] for k in ("general", "accented", "short_turns", "scripted")}
    groups["recorded"] = [r for r in rows if r["group"] != "scripted"]
    summary = {k: summarize(v) for k, v in groups.items()}
    isolated_path = out / "completion-only.jsonl"
    if isolated_path.exists():
        traces = read_by_id(isolated_path)
        assert asr.keys() == traces.keys()
        alternative = {i: paired(case, traces[i]) for i, case in asr.items()}
        summary["completion_only"] = {
            group: summarize([alternative[r["id"]] for r in members])
            for group, members in groups.items()
        }
        for r in rows:
            alt = alternative[r["id"]]
            r.update(completion_only=alt["gate"], completion_only_ms=alt["gate_ms"])
    (out / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    score(args.out, args.smoke)
