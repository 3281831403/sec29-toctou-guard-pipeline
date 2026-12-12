"""Contract checks derived from the task text.

``tests/test_public.py`` carries the batch generator and the independent
reference.  Its ``reference_rows`` keeps a target with zero raced pairs at
floor zero; the task text is explicit that such a target is never a hit
("a target with no race must not be counted as a hit when the floor is 0"), so
the reference used here drops zero-race targets.  Everything else matches the
public helper.
"""

from __future__ import annotations

import copy
import random

from tcg import Tally, cache, index, pipeline, query

from test_public import (
    BAD_SPECS,
    CAPACITIES,
    EXPECTED_FIELDS,
    FLOORS,
    SUBJECTS,
    TAKES,
    batch_with_rejects,
    make_lines,
    make_specs,
    malformed_24,
    parse_reference,
    spec_at,
)


def task_rows(records, spec):
    """Only raced pairs count; a target with no race is never a hit."""
    slots = {}
    for record in records:
        if record["job"] != spec["job"] or record["verdict"] != "raced":
            continue
        slot = slots.setdefault(record["target"], [0, 0])
        slot[0] += 1
        if record["skew"] > slot[1]:
            slot[1] = record["skew"]
    rows = [
        {"target": item, "windows": count, "worst_skew": peak}
        for item, (count, peak) in slots.items()
        if count >= spec["min_windows"] and count > 0
    ]
    rows.sort(key=lambda row: (-row["windows"], -row["worst_skew"], row["target"]))
    return rows[: spec["take"]]


# A hand-built batch: one target has only stable pairs, one has only raced
# pairs and one is mixed.
FIXTURE = [
    "job-02\t/srv/etc/aaa.conf\t3\tstable",
    "job-02\t/srv/etc/aaa.conf\t5\tstable",
    "job-02\t/srv/etc/bbb.conf\t4\traced",
    "job-02\t/srv/etc/ccc.conf\t6\tstable",
    "job-02\t/srv/etc/ccc.conf\t2\traced",
    "job-02\t/srv/etc/ccc.conf\t7\traced",
]


def test_floor_zero_drops_race_less_target():
    state = pipeline.open_batch(FIXTURE)
    rows = pipeline.ask(state, spec_at("job-02", 0, 8))["rows"]
    by_target = {row["target"]: row for row in rows}
    assert "/srv/etc/aaa.conf" not in by_target
    assert by_target["/srv/etc/bbb.conf"] == {
        "target": "/srv/etc/bbb.conf", "windows": 1, "worst_skew": 4
    }
    assert by_target["/srv/etc/ccc.conf"] == {
        "target": "/srv/etc/ccc.conf", "windows": 2, "worst_skew": 7
    }
    assert all(row["windows"] >= 1 for row in rows)


def test_rows_match_task_reference_exactly():
    for seed in range(1, 21):
        lines = make_lines(seed, 240)
        reference = parse_reference(lines)
        state = pipeline.open_batch(lines)
        for spec in make_specs(seed, 20):
            assert pipeline.ask(state, spec)["rows"] == task_rows(reference, spec), spec


def test_take_prefix_and_row_shape():
    lines = make_lines(12, 240)
    state = pipeline.open_batch(lines)
    reference = parse_reference(lines)
    for job in SUBJECTS[:4]:
        for floor in FLOORS:
            two = pipeline.ask(state, spec_at(job, floor, 2))["rows"]
            six = pipeline.ask(state, spec_at(job, floor, 6))["rows"]
            assert two == six[:2]
            assert six == task_rows(reference, spec_at(job, floor, 6))
            for row in six:
                assert set(row) == {"target", "windows", "worst_skew"}
                assert isinstance(row["windows"], int) and not isinstance(row["windows"], bool)
                assert row["windows"] >= 1 and row["worst_skew"] >= 1


def test_capacity_is_order_invariant_and_bounded():
    lines = make_lines(12, 240)
    reference = parse_reference(lines)
    specs = [spec_at(SUBJECTS[i % 8], FLOORS[i % len(FLOORS)], TAKES[i % len(TAKES)])
             for i in range(14)]
    expected = {i: task_rows(reference, spec) for i, spec in enumerate(specs)}
    rng = random.Random(5)
    for capacity in CAPACITIES:
        orders = [list(range(14)), list(range(13, -1, -1))]
        for _ in range(3):
            order = list(range(14))
            rng.shuffle(order)
            orders.append(order)
        for order in orders:
            state = pipeline.open_batch(lines, capacity=capacity)
            for position in order:
                got = pipeline.ask(state, specs[position])["rows"]
                assert got == expected[position], (capacity, position)
                assert state["memo"].stats()["size"] <= capacity


def test_caller_mutation_does_not_leak():
    lines = make_lines(12, 240)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    spec = spec_at(SUBJECTS[0], 1, 6)
    want = task_rows(reference, spec)
    rows = pipeline.ask(state, spec)["rows"]
    assert rows == want
    rows[0]["target"] = "MUTATED"
    rows[0]["windows"] = 999
    rows.clear()
    assert pipeline.ask(state, spec)["rows"] == want


def test_refused_questions_are_a_non_event():
    state = pipeline.open_batch(make_lines(22, 80))
    before_text = pipeline.text(state)
    before_bytes = index.serialize(state["index"])
    before_stats = copy.deepcopy(state["stats"])
    before_units = state["tally"].units
    before_memo = state["memo"].stats()
    for bad in BAD_SPECS:
        answer = pipeline.ask(state, bad)
        assert answer["ok"] is False
        assert answer["reason"]
        assert answer["rows"] == []
    assert pipeline.text(state) == before_text
    assert index.serialize(state["index"]) == before_bytes
    assert state["stats"] == before_stats
    assert state["tally"].units == before_units
    assert state["memo"].stats() == before_memo


def test_intake_counts_and_five_codes():
    lines = batch_with_rejects(21, 300, 18)
    tally = Tally()
    state = pipeline.open_batch(lines, tally=tally)
    report = pipeline.summary(state)
    assert report["accepted"] == 282
    assert report["rejected"] == 18
    assert report["records"] == 282
    assert sum(report["reject_reasons"].values()) == 18
    assert report["reject_reasons"] == {
        "bad_job": 4, "bad_shape": 4, "bad_skew": 3, "bad_target": 4, "bad_verdict": 3
    }
    assert tally.units <= 1500
    assert set(report) == EXPECTED_FIELDS and len(report) == 11

    malformed = pipeline.summary(pipeline.open_batch(malformed_24()))
    assert malformed["accepted"] == 0
    assert malformed["rejected"] == 23  # the public list holds 23 distinct lines
    assert all(malformed["reject_reasons"].get(code, 0) >= 1
               for code in ("bad_shape", "bad_job", "bad_target", "bad_skew", "bad_verdict"))


def test_payload_is_deterministic_and_roundtrips():
    lines = batch_with_rejects(21, 300, 18)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    data = index.serialize(state["index"])
    assert len(data) <= 14023
    assert index.serialize(state["index"]) == data

    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in make_specs(33, 6):
        assert query.run(restored, cache.Memo(4), spec) == task_rows(reference, spec)

    other = pipeline.open_batch(batch_with_rejects(21, 300, 18))
    assert index.serialize(other["index"]) == data
    assert pipeline.text(other) == pipeline.text(state)


def test_warm_replay_is_nearly_free():
    lines = batch_with_rejects(21, 300, 18)
    state = pipeline.open_batch(lines)
    specs = [spec_at(SUBJECTS[i % 3], FLOORS[i % len(FLOORS)], 5)
             for i in range(3)]
    before = state["tally"].units
    first = [pipeline.ask(state, spec)["rows"] for spec in specs]
    first_cost = state["tally"].units - before
    before = state["tally"].units
    second = [pipeline.ask(state, spec)["rows"] for spec in specs]
    second_cost = state["tally"].units - before
    assert first == second
    assert first_cost > 0 and second_cost <= 0.05 * first_cost
