"""Check-then-use window audit.

Stages exchange plain dicts; these shapes are the frozen contract:

    Record = {"id": int, "job": str, "target": str, "skew": int,
              "verdict": str}
    Row    = {"target": str, "windows": int, "worst_skew": int}
    Spec   = {"job": str, "min_windows": int, "take": int}

One line is one pair a nightly job performed: which job, which file it inspected
and then touched, how far apart the two moments sit in milliseconds, and whether
the pair came out stable or raced.  A row is one file on one job: how many raced
pairs it carried and the widest gap behind them.

Every stage charges abstract work units for what it touches.  A caller may hand
in a :class:`Tally`; without one the stage keeps a throw-away counter.
"""

from __future__ import annotations

__all__ = ["Tally", "STATES", "__version__"]

__version__ = "1"

STATES = (("stable", "raced"))


class Tally:
    """Counts abstract work units charged by the stages that touch a line."""

    __slots__ = ("units",)

    def __init__(self):
        self.units = 0

    def charge(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.units += amount

    def reset(self):
        self.units = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Tally(units=%d)" % self.units
