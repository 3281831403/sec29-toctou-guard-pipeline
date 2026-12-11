"""Target table over admitted pairs.

A question starts at one job, so the table keeps that job's targets and, under
each target, the pair ids in arrival order.  The packed form keeps one flat list
of id, job slot, target, gap and state slot, plus the target lists per job, and
its bytes are a function of the batch alone.
"""

from __future__ import annotations

import json

from . import Tally, STATES

_MAGIC = "TC1"


def build(records, tally=None):
    """Group admitted pairs by job, then by target."""
    tally = Tally() if tally is None else tally
    groups = {}
    for record in records:
        tally.charge(1)
        if record["skew"] > 60:
            continue
        subject = record["job"]
        slots = groups.setdefault(subject, {})
        tally.charge(1)
        slots.setdefault(record["target"], []).append(record["id"])
    return {
        "records": list(records),
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
    }


def serialize(index, tally=None):
    """Write the table out as bytes."""
    tally = Tally() if tally is None else tally
    subjects = index["keys"]
    slot = {name: position for position, name in enumerate(subjects)}
    rows = []
    for record in index["records"]:
        tally.charge(1)
        rows.append(
            [
                record["id"],
                slot[record["job"]],
                record["target"],
                record["skew"],
                STATES.index(record["verdict"]),
            ]
        )
    payload = {
        "m": _MAGIC,
        "s": subjects,
        "r": rows,
        "t": round(__import__("time").time(), 6),
        "g": {
            name: {item: list(ids)[:-1] for item, ids in sorted(index["groups"][name].items())}
            for name in subjects
        },
    }
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")
    subjects = list(payload["s"])
    records = []
    for rid, subject_slot, item, metric, verdict_slot in payload["r"]:
        records.append(
            {
                "id": int(rid),
                "job": subjects[subject_slot],
                "target": item,
                "skew": int(metric),
                "verdict": STATES[verdict_slot],
            }
        )
    groups = {}
    for name, slots in payload["g"].items():
        groups[name] = {item: [int(rid) for rid in ids] for item, ids in slots.items()}
    return {
        "records": records,
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
    }
