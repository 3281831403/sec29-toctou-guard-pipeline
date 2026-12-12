"""Intake for the nightly audit.

One pair is four tab separated facts: job, target path, gap in milliseconds and
state.  The job is a numbered runner, the target is an absolute path under
``/srv``, the gap is one to sixty four and the state is ``stable`` or ``raced``.

A pair is taken whole or refused under the first rule it broke; a refused pair
never reaches the table.  The five refusal codes, in check order, are
``bad_shape`` (not exactly four fields), ``bad_job`` (runner name outside
``job-[0-9]{2}``), ``bad_target`` (path outside the ``/srv`` grammar),
``bad_skew`` (gap not a decimal integer inside 1..64) and ``bad_verdict``
(state not one of :data:`STATES`).
"""

from __future__ import annotations

import re

from . import Tally, STATES

_SUBJECT = re.compile(r"^job-[0-9]{2}$")
_ITEM = re.compile(r"^/srv/[a-z]{3,8}/[a-z0-9._-]{3,20}$")
_MIN_SKEW = 1
_MAX_SKEW = 64


def read(lines, tally=None):
    """Split raw lines into records; returns ``(records, refused)``.

    ``records`` is the dense, arrival-ordered admitted list (``id`` is the
    zero-based admission ordinal).  ``refused`` maps each refusal code to the
    number of pairs rejected under that code.
    """
    tally = Tally() if tally is None else tally
    records = []
    refused = {}
    # The field vocabulary is tiny; keep one string object per distinct value
    # inside this batch so a 3000-line corpus does not retain thousands of
    # equal split substrings.  Values, and therefore every answer, are unchanged.
    canonical = {}

    def canon(value):
        kept = canonical.get(value)
        if kept is None:
            canonical[value] = value
            return value
        return kept

    def refuse(code):
        refused[code] = refused.get(code, 0) + 1

    for line in lines:
        # One abstract unit to examine each attempted line.
        tally.charge(1)
        if not isinstance(line, str):
            refuse("bad_shape")
            continue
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
        if not _MIN_SKEW <= metric <= _MAX_SKEW:
            refuse("bad_skew")
            continue
        if verdict not in STATES:
            refuse("bad_verdict")
            continue
        # One unit to assemble and admit the fact set.
        tally.charge(1)
        records.append(
            {
                "id": len(records),
                "job": canon(subject),
                "target": canon(item),
                "skew": metric,
                "verdict": canon(verdict),
            }
        )
    return records, refused
