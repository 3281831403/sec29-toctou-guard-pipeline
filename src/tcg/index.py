"""Target table over admitted pairs.

A question starts at one job, so the table keeps that job's targets and, under
each target, the pair ids in arrival order.  The table also keeps ``summary``:
per job and target the raced-pair count, the widest gap among raced pairs and
the total pair count.  Questions read that summary, so they touch a handful of
target slots instead of every admitted pair.

The packed form keeps one flat list of id, job slot, target, gap and state slot
plus the job names.  Its bytes are a canonical function of the batch alone: no
clock, no set iteration order, compact separators and sorted keys.  A restored
table is rebuilt through :func:`build`, so re-serializing it reproduces the
original bytes exactly.
"""

from __future__ import annotations

import json

from . import Tally, STATES

_MAGIC = "TC1"


def build(records, tally=None):
    """Group admitted pairs by job, then by target.

    ``groups`` maps job -> target -> every admitted pair id in arrival order.
    ``summary`` maps job -> target -> ``[raced, peak, total]``; only the raced
    count and the widest raced gap feed the row columns, the total is carried
    so the table round-trips without re-walking the pairs.
    """
    tally = Tally() if tally is None else tally
    groups = {}
    summary = {}
    for record in records:
        tally.charge(1)
        subject = record["job"]
        slots = groups.setdefault(subject, {})
        tally.charge(1)
        slots.setdefault(record["target"], []).append(record["id"])
        slot = summary.setdefault(subject, {}).setdefault(record["target"], [0, 0, 0])
        slot[2] += 1
        if record["verdict"] == "raced":
            slot[0] += 1
            if record["skew"] > slot[1]:
                slot[1] = record["skew"]
    return {
        "records": records,
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "summary": summary,
        "keys": sorted(groups),
    }


def serialize(index, tally=None):
    """Write the table out as canonical deterministic bytes."""
    tally = Tally() if tally is None else tally
    subjects = index["keys"]
    job_slot = {name: position for position, name in enumerate(subjects)}
    state_slot = {name: position for position, name in enumerate(STATES)}
    rows = []
    for record in index["records"]:
        tally.charge(1)
        rows.append(
            [
                record["id"],
                job_slot[record["job"]],
                record["target"],
                record["skew"],
                state_slot[record["verdict"]],
            ]
        )
    payload = {"m": _MAGIC, "s": subjects, "r": rows}
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")
    subjects = list(payload["s"])
    records = []
    for rid, subject_slot, item, metric, verdict_slot in payload["r"]:
        records.append(
            {
                "id": int(rid),
                "job": subjects[int(subject_slot)],
                "target": item,
                "skew": int(metric),
                "verdict": STATES[int(verdict_slot)],
            }
        )
    return build(records)
