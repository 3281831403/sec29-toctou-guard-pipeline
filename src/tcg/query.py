"""Question screening and row assembly.

A question names a job, a floor on raced pairs and a cap on rows.  Screening is
strict: exactly the three keys ``job``/``min_windows``/``take``, a job shaped
like ``job-[0-9]{2}``, an integer floor in ``0..8`` (booleans are not integers)
and an integer cap in ``1..10``.  A refused question moves nothing: it is not
counted, charged or cached.

Only raced pairs count.  The windows column counts them per target, the widest
column is the largest gap among them, targets below the floor are dropped (a
target with no raced pair never appears, even at floor zero), and the full
ranked list is ordered by windows, then gap, then name before the cap is
applied -- so a ``take=2`` answer is always the head of the ``take=6`` answer
for the same question.
"""

from __future__ import annotations

import re

from . import Tally

_SUBJECT = re.compile(r"^job-[0-9]{2}$")

_SPEC_KEYS = frozenset(("job", "min_windows", "take"))
_FLOOR_MIN, _FLOOR_MAX = 0, 8
_TAKE_MIN, _TAKE_MAX = 1, 10


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if set(spec) != _SPEC_KEYS:
        return False, "spec_keys"
    subject = spec["job"]
    if not isinstance(subject, str) or not _SUBJECT.match(subject):
        return False, "spec_job"
    floor = spec["min_windows"]
    if not _is_int(floor) or not _FLOOR_MIN <= floor <= _FLOOR_MAX:
        return False, "spec_floor"
    take = spec["take"]
    if not _is_int(take) or not _TAKE_MIN <= take <= _TAKE_MAX:
        return False, "spec_take"
    return True, ""


def _job_slots(index, subject):
    """Return ``target -> [raced, peak, total]`` for one job.

    Uses the table's precomputed summary when present and falls back to
    deriving it from the raw pairs for hand-built indexes.
    """
    summary = index.get("summary")
    if summary is not None:
        return summary.get(subject, {})
    by_id = index.get("by_id")
    if by_id is None:
        by_id = {record["id"]: record for record in index.get("records", [])}
    slots = {}
    for item, ids in index.get("groups", {}).get(subject, {}).items():
        slot = slots.setdefault(item, [0, 0, 0])
        for rid in ids:
            record = by_id[rid]
            slot[2] += 1
            if record["verdict"] == "raced":
                slot[0] += 1
                if record["skew"] > slot[1]:
                    slot[1] = record["skew"]
    return slots


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    subject = spec["job"]
    floor = spec["min_windows"]
    take = spec["take"]
    key = (subject, floor, take)

    ready = memo.take(key)
    if ready is not None:
        # A hot-zone hit does no table work and charges no units.
        return ready

    rows = []
    for item, slot in _job_slots(index, subject).items():
        tally.charge(1)  # one grouped target slot examined
        windows, peak = slot[0], slot[1]
        # A target with no raced pair is never a hit, whatever the floor.
        if windows < floor or windows == 0:
            continue
        rows.append({"target": item, "windows": windows, "worst_skew": peak})

    # Rank the whole eligible list first; only then apply the cap.
    rows.sort(key=lambda row: (-row["windows"], -row["worst_skew"], row["target"]))
    if len(rows) > take:
        rows = rows[:take]
    tally.charge(len(rows))  # one unit per delivered row

    memo.hold(key, rows)
    return rows
