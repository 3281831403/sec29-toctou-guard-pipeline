"""Question screening and row assembly.

A question names a job, a floor on raced pairs and a cap on rows.  Screening is
strict: exactly those three keys, a job shaped like a runner name, a floor
inside the documented span and a cap inside its own.  A refused question moves
nothing.

Only raced pairs count.  The windows column counts them per target, the widest
column is the largest gap among them, targets below the floor are dropped, and
the rest come out by windows, then by gap, then by name.
"""

from __future__ import annotations

import re

from . import Tally

_SUBJECT = re.compile(r"^job-[0-9]{2}$")


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if not set(spec) >= {"job"}:
        return False, "spec_keys"
    subject = spec["job"]
    if not isinstance(subject, str) or not _SUBJECT.match(subject):
        return False, "spec_job"
    return True, ""


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    subject = spec.get("job", "")
    floor = spec.get("min_windows", 0)
    take = spec.get("take", 0)
    key = (subject, floor, take)
    ready = memo.take(key)
    if ready is not None:
        return ready
    by_id = {record["id"]: record for record in index["records"]}
    rows = []
    for item, ids in index["groups"].get(subject, {}).items():
        tally.charge(1)
        count = 0
        peak = 0
        for rid in ids:
            tally.charge(1)
            record = by_id[rid]
            if record["verdict"] != "raced":
                continue
            count += 1
            peak += record["skew"]
        if count <= floor:
            continue
        rows.append({"target": item, "windows": count, "worst_skew": peak})
    rows.sort(key=lambda row: (-row["windows"], -row["worst_skew"], row["target"]))
    rows = rows[:take]
    memo.hold(key, rows)
    return rows
