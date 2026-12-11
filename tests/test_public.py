"""Public checks for the check-then-use audit.

The audit is generated deterministically, so a failure is reproducible.  These
checks pin what a batch reports about itself, what a row looks like, how the
floor trims a row list, and that a broken line never reaches the table.
"""

from __future__ import annotations

import json
import random
import re

from tcg import STATES, pipeline

CORPUS = 300
BAD = 18
QUERIES = 30
CAPACITY = 4

LARGE_CORPUS = 3000
LARGE_BAD = 180
LARGE_QUERIES = 300

ACCEPTED = CORPUS - BAD
LARGE_ACCEPTED = LARGE_CORPUS - LARGE_BAD

SUBJECTS = tuple("job-%02d" % position for position in range(1, 13))
ITEMS = (
    "/srv/etc/app.conf",
    "/srv/etc/limits.conf",
    "/srv/var/state.db",
    "/srv/var/cache.bin",
    "/srv/opt/agent.bin",
    "/srv/opt/render.toml",
    "/srv/home/owner.key",
    "/srv/home/notes.md",
    "/srv/tmp/upload.part",
)
FLOORS = (0, 1, 2, 4, 6)
TAKES = (1, 2, 3, 4, 6)
CAPACITIES = (0, 1, 2, 4)

EXPECTED_FIELDS = {
    "accepted",
    "rejected",
    "reject_reasons",
    "records",
    "jobs",
    "requests",
    "served",
    "memo_hits",
    "memo_misses",
    "top_jobs",
    "version",
}

_SUBJECT_RE = re.compile("^job-[0-9]{2}$")
_ITEM_RE = re.compile("^/srv/[a-z]{3,8}/[a-z0-9._-]{3,20}$")


def make_lines(seed, n):
    """Deterministic nightly audit: jobs first, then a seeded spread."""
    rng = random.Random(seed)
    out = []
    for position in range(n):
        if position < len(SUBJECTS):
            subject = SUBJECTS[position]
        else:
            subject = rng.choice(SUBJECTS)
        item = rng.choice(ITEMS)
        verdict = "raced" if rng.random() < 0.55 else "stable"
        out.append("\t".join([
            subject,
            item,
            str(rng.randint(1, 64)),
            verdict,
        ]))
    return out


def bad_lines():
    """Eighteen broken pairs, spread over the five refusal codes."""
    return [
        "job-01\t/srv/etc/app.conf\t12",
        "job-01\t/srv/etc/app.conf\t12\traced\textra",
        "",
        "   ",
        "JOB-01\t/srv/etc/app.conf\t12\traced",
        "job-1\t/srv/etc/app.conf\t12\traced",
        "job_01\t/srv/etc/app.conf\t12\traced",
        "job-001\t/srv/etc/app.conf\t12\traced",
        "job-01\tsrv/etc/app.conf\t12\traced",
        "job-01\t/SRV/etc/app.conf\t12\traced",
        "job-01\t/srv/etc/app.conf!\t12\traced",
        "job-01\t\t12\traced",
        "job-01\t/srv/etc/app.conf\t0\traced",
        "job-01\t/srv/etc/app.conf\t65\traced",
        "job-01\t/srv/etc/app.conf\tx\traced",
        "job-01\t/srv/etc/app.conf\t12\tRACED",
        "job-01\t/srv/etc/app.conf\t12\traced_x",
        "job-01\t/srv/etc/app.conf\t12\tdirty",
    ]


def malformed_24():
    """Twenty four broken lines spread over the five refusal codes."""
    return [
        "job-01\t/srv/etc/app.conf\t12",
        "job-01\t/srv/etc/app.conf\t12\traced\textra",
        "",
        "  ",
        "JOB-01\t/srv/etc/app.conf\t12\traced",
        "job-1\t/srv/etc/app.conf\t12\traced",
        "job_01\t/srv/etc/app.conf\t12\traced",
        "job-001\t/srv/etc/app.conf\t12\traced",
        "runner\t/srv/etc/app.conf\t12\traced",
        "job-01\tsrv/etc/app.conf\t12\traced",
        "job-01\t/SRV/etc/app.conf\t12\traced",
        "job-01\t/srv/etc/app.conf!\t12\traced",
        "job-01\t\t12\traced",
        "job-01\t/srv/etc/app.conf\t\traced",
        "job-01\t/srv/etc/app.conf\t0\traced",
        "job-01\t/srv/etc/app.conf\t65\traced",
        "job-01\t/srv/etc/app.conf\tx\traced",
        "job-01\t/srv/etc/app.conf\t-3\traced",
        "job-01\t/srv/etc/app.conf\t 12\traced",
        "job-01\t/srv/etc/app.conf\t12\tRACED",
        "job-01\t/srv/etc/app.conf\t12\traced_x",
        "job-01\t/srv/etc/app.conf\t12\tdirty",
        "job-01\t/srv/etc/app.conf\t12\t",
    ]


def batch_with_rejects(seed, total, bad):
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split("\t")
        if len(parts) != 4:
            continue
        subject, item, metric_text, verdict = parts
        if not _SUBJECT_RE.match(subject):
            continue
        if not _ITEM_RE.match(item):
            continue
        if not metric_text.isdigit() or not 1 <= int(metric_text) <= 64:
            continue
        if verdict not in STATES:
            continue
        records.append(
            {
                "id": len(records),
                "job": subject,
                "target": item,
                "skew": int(metric_text),
                "verdict": verdict,
            }
        )
    return records


def reference_rows(records, spec):
    """Independent answer to one question, from records only."""
    groups = {}
    for record in records:
        if record["job"] != spec["job"]:
            continue
        slot = groups.setdefault(record["target"], {"count": 0, "peak": 0})
        if record["verdict"] != "raced":
            continue
        slot["count"] += 1
        if record["skew"] > slot["peak"]:
            slot["peak"] = record["skew"]
    rows = [
        {"target": item, "windows": slot["count"], "worst_skew": slot["peak"]}
        for item, slot in groups.items()
        if slot["count"] >= spec["min_windows"]
    ]
    rows.sort(key=lambda row: (-row["windows"], -row["worst_skew"], row["target"]))
    return rows[: spec["take"]]


def spec_at(subject, floor, take):
    return {"job": subject, "min_windows": floor, "take": take}


def make_specs(seed, n, take=None):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        out.append(spec_at(rng.choice(SUBJECTS), rng.choice(FLOORS),
                           take if take is not None else rng.choice(TAKES)))
    return out


def f1(got, want):
    got_items = {row["target"] for row in got}
    want_items = {row["target"] for row in want}
    if not want_items:
        return 1.0 if not got_items else 0.0
    if not got_items:
        return 0.0
    common = len(got_items & want_items)
    if not common:
        return 0.0
    precision = common / len(got_items)
    recall = common / len(want_items)
    return 2 * precision * recall / (precision + recall)


BAD_SPECS = [
    "not a question",
    None,
    9,
    {},
    {"job": SUBJECTS[0], "min_windows": 1},
    {"job": SUBJECTS[0], "min_windows": 1, "take": 3, "target": 1},
    {"job": "", "min_windows": 1, "take": 3},
    {"target": SUBJECTS[0], "min_windows": 1, "take": 3},
    {"job": SUBJECTS[0].upper(), "min_windows": 1, "take": 3},
    {"job": SUBJECTS[0], "min_windows": -1, "take": 3},
    {"job": SUBJECTS[0], "min_windows": 8 + 1, "take": 3},
    {"job": SUBJECTS[0], "min_windows": 1, "take": 0},
    {"job": SUBJECTS[0], "min_windows": 1, "take": 10 + 1},
    {"job": SUBJECTS[0], "min_windows": True, "take": 3},
]



def test_batch_counts_taken_and_refused_lines():
    lines = make_lines(11, 48) + bad_lines()
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == 48
    assert report["rejected"] == BAD
    assert report["records"] == 48
    assert sum(report["reject_reasons"].values()) == BAD


def test_row_shape_and_ranking():
    lines = make_lines(12, 240)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    spec = spec_at(SUBJECTS[0], 1, 5)
    answer = pipeline.ask(state, spec)
    assert answer["ok"] is True
    rows = answer["rows"]
    assert isinstance(rows, list)
    assert rows
    assert len(rows) <= 5
    for row in rows:
        assert set(row) == {"target", "windows", "worst_skew"}
        assert isinstance(row["windows"], int) and not isinstance(row["windows"], bool)
        assert isinstance(row["worst_skew"], int)
        assert row["windows"] >= 1
        assert row["worst_skew"] >= 1
    assert [(row["target"], row["windows"], row["worst_skew"]) for row in rows] == [
        (row["target"], row["windows"], row["worst_skew"]) for row in reference_rows(reference, spec)
    ]
    order = [(-row["windows"], -row["worst_skew"], row["target"]) for row in rows]
    assert order == sorted(order)


def test_floor_narrows_the_row_list():
    lines = make_lines(13, 200)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    for floor in FLOORS:
        spec = spec_at(SUBJECTS[1], floor, 10)
        got = pipeline.ask(state, spec)["rows"]
        assert got == reference_rows(reference, spec), floor
        assert all(row["windows"] >= floor for row in got), floor


def test_refused_lines_stay_out_of_the_table():
    good = make_lines(14, 32)
    lines = good[:16] + bad_lines() + good[16:]
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == 32
    assert report["rejected"] == BAD
    assert report["records"] == 32
    assert len(state["index"]["records"]) == 32


def test_summary_columns():
    lines = make_lines(15, 64)
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "1"
    assert report["accepted"] == 64
    assert isinstance(report["top_jobs"], list)
    assert len(report["top_jobs"]) <= 3
    assert json.loads(pipeline.text(state)) == report
