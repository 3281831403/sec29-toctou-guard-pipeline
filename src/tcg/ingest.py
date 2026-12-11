"""Intake for the nightly audit.

One pair is four tab separated facts: job, target path, gap in milliseconds and
state.  The job is a numbered runner, the target is an absolute path under
``/srv``, the gap is one to sixty four and the state is ``stable`` or ``raced``.

A pair is taken whole or refused under the first rule it broke; a refused pair
never reaches the table.
"""

from __future__ import annotations

import re

from . import Tally, STATES

_SUBJECT = re.compile(r"^job-[0-9]{2}$")
_ITEM = re.compile(r"^/srv/[a-z]{3,8}/[a-z0-9._-]{3,20}$")


def read(lines, tally=None):
    """Split raw lines into records; returns ``(records, refused)``."""
    tally = Tally() if tally is None else tally
    records = []
    refused = {}

    def refuse(code):
        refused[code] = refused.get(code, 0) + 1

    for line in lines:
        tally.charge(1)
        parts = line.strip().split("\t")
        if len(parts) != 4:
            refuse("bad_shape")
            continue
        subject, item, metric_text, verdict = parts
        if not _SUBJECT.match(subject):
            refuse("bad_job")
            continue
        if not _ITEM.match(item):
            refuse("bad_target")
            continue
        if not metric_text.isdigit():
            refuse("bad_skew")
            continue
        metric = int(metric_text)
        if verdict not in STATES:
            refuse("bad_verdict")
            continue
        tally.charge(1)
        records.append(
            {
                "id": len(records),
                "job": subject,
                "target": item,
                "skew": metric,
                "verdict": verdict,
            }
        )
    return records, refused
