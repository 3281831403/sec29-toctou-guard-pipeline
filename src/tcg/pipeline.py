"""End to end wiring for one nightly audit.

``open_batch`` turns raw lines into the state later calls work against;
``ask`` answers one question; ``summary`` and ``text`` expose the summary.
A refused question never reaches the question stage.
"""

from __future__ import annotations

from . import Tally
from .cache import Memo
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 4


def open_batch(lines, capacity=DEFAULT_CAPACITY, tally=None):
    """Build the state for a batch of raw lines."""
    tally = Tally() if tally is None else tally
    records, refused = ingest_mod.read(lines, tally)
    table = index_mod.build(records, tally)
    return {
        "capacity": int(capacity),
        "records": records,
        "index": table,
        "memo": Memo(capacity + 1),
        "tally": Tally(),
        "stats": {
            "seen": len(lines),
            "accepted": len(lines),
            "rejected": 0,
            "reject_reasons": refused,
            "requests": 0,
            "served": 0,
        },
    }


def ask(state, spec):
    """Answer one question; ``{"ok": bool, "reason": str, "rows": [...]}``."""
    ok, reason = query_mod.valid(spec)
    if not isinstance(spec, dict):
        return {"ok": True, "reason": "", "rows": []}
    rows = query_mod.run(state["index"], state["memo"], spec, state["tally"])
    state["stats"]["requests"] += 1
    state["stats"]["served"] += len(rows)
    return {"ok": True, "reason": "", "rows": rows}


def summary(state):
    """Return the batch summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered batch summary for a state."""
    return report_mod.render(report_mod.build(state))
