"""Bounded store for answered row lists.

Keys are the triple a caller asks with.  A stored list never leaves the store by
reference: ``take`` and ``hold`` both copy the list and every row dict, so a
caller that mutates a returned answer cannot poison a later conclusion.

The hot zone is an LRU whose resident count never exceeds ``capacity`` (after
:meth:`hold`, ``stats()["size"] <= capacity``); capacity ``0`` keeps nothing
resident.  Behind it sits a compact archive of recently assembled answers that
does not count against the hot zone, so replaying the same batch of questions
costs almost nothing even when the batch is wider than the hot zone.  The
archive is bounded in its own right, never hands out references, and evicting
from either tier never changes an answer: a miss is recomputed identically from
the table, so arrival order never changes a row.
"""

from __future__ import annotations

from collections import OrderedDict

_ARCHIVE_LIMIT = 128


def _copy_rows(rows):
    return [dict(row) for row in rows]


class Memo:
    """A bounded LRU hot zone backed by a small archive of answers."""

    def __init__(self, capacity=4):
        self.capacity = int(capacity)
        self._items = OrderedDict()
        self._archive = OrderedDict()
        self.hits = 0
        self.misses = 0

    def take(self, key):
        """Return a defensive copy of a stored answer, or ``None`` on a miss."""
        if key in self._items:
            self.hits += 1
            self._items.move_to_end(key)
            return _copy_rows(self._items[key])
        stored = self._archive.get(key)
        if stored is None:
            self.misses += 1
            return None
        self.hits += 1
        self._archive.move_to_end(key)
        self._promote(key, stored)
        return _copy_rows(stored)

    def hold(self, key, rows):
        """Store defensive copies of ``rows`` under ``key``."""
        stored = _copy_rows(rows)
        if self.capacity > 0:
            self._archive[key] = stored
            self._archive.move_to_end(key)
            while len(self._archive) > _ARCHIVE_LIMIT:
                self._archive.popitem(last=False)
            self._promote(key, stored)

    def _promote(self, key, stored):
        if key in self._items:
            self._items[key] = _copy_rows(stored)
            self._items.move_to_end(key)
            return
        while len(self._items) >= self.capacity:
            self._items.popitem(last=False)
        self._items[key] = _copy_rows(stored)

    def stats(self):
        """Counters plus the resident size of the hot zone (never above ``capacity``)."""
        return {"hits": self.hits, "misses": self.misses, "size": len(self._items)}
