"""Recording plays without duplicates.

Spotify reports the same play in two places that never quite agree:

- the archive export ("ts", whole seconds, exact ms_played, skip flags);
- the live recently-played API ("played_at", milliseconds, no play length).

The same play can differ by a second or two between the two. So:

- a live play within +/-3 s of any stored play of the same track is a duplicate;
- an archive play with the exact same timestamp as a stored archive play is a duplicate;
- an archive play within +/-3 s of a live play *upgrades* that row with the
  exact archive data, instead of adding a second copy.
"""

from __future__ import annotations

from bisect import bisect_left, insort
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import Connection, bindparam, insert, select, update

from .. import db

DEDUP_WINDOW_MS = 3_000


def parse_ts(value: str) -> int:
    """ISO-8601 ('2026-12-08T12:09:30.722Z' or '...:30Z') to epoch ms."""
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def is_skip(skipped, reason_end, ms_played) -> bool | None:
    """Spotify's own flag, or a forward-button press within 30 s."""
    if skipped:
        return True
    if reason_end == "fwdbtn" and (ms_played or 0) < 30_000:
        return True
    if skipped is None and reason_end is None:
        return None
    return False


@dataclass
class _Entry:
    played_at: int
    id: int | None
    source: str
    ms_played: int
    ms_estimated: bool


@dataclass
class Counts:
    received: int = 0
    inserted: int = 0
    merged: int = 0
    duplicates: int = 0
    skipped: int = 0
    filled: int = 0

    def as_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class PlayWriter:
    """Loads a user's existing plays into memory and writes new ones in batches."""

    conn: Connection
    user_id: int
    since_ms: int | None = None
    counts: Counts = field(default_factory=Counts)

    def __post_init__(self):
        self._times: dict[int, list[int]] = {}
        self._entries: dict[int, list[_Entry]] = {}
        self._pending_inserts: list[dict] = []
        self._pending_updates: list[dict] = []
        p = db.plays
        query = select(p.c.id, p.c.track_id, p.c.played_at, p.c.source, p.c.ms_played, p.c.ms_estimated).where(
            p.c.user_id == self.user_id
        )
        if self.since_ms is not None:
            query = query.where(p.c.played_at >= self.since_ms - DEDUP_WINDOW_MS)
        for row in self.conn.execute(query):
            self._remember(row.track_id, _Entry(row.played_at, row.id, row.source, row.ms_played, bool(row.ms_estimated)))

    # -- index helpers
    def _remember(self, track_id: int, entry: _Entry) -> None:
        times = self._times.setdefault(track_id, [])
        entries = self._entries.setdefault(track_id, [])
        i = bisect_left(times, entry.played_at)
        times.insert(i, entry.played_at)
        entries.insert(i, entry)

    def _near(self, track_id: int, played_at: int) -> list[_Entry]:
        times = self._times.get(track_id)
        if not times:
            return []
        lo = bisect_left(times, played_at - DEDUP_WINDOW_MS)
        hi = bisect_left(times, played_at + DEDUP_WINDOW_MS + 1)
        return self._entries[track_id][lo:hi]

    # -- public
    def add_live(self, track_id: int, played_at: int, duration_ms: int | None) -> str:
        self.counts.received += 1
        near = self._near(track_id, played_at)
        if near:
            entry = near[0]
            if entry.id and entry.source == "live" and entry.ms_played == 0 and duration_ms:
                self._pending_updates.append({"_id": entry.id, "ms_played": duration_ms, "ms_estimated": True})
                entry.ms_played = duration_ms
                self.counts.filled += 1
                return "filled"
            self.counts.duplicates += 1
            return "duplicate"
        row = dict(
            user_id=self.user_id,
            track_id=track_id,
            played_at=played_at,
            ms_played=int(duration_ms or 0),
            ms_estimated=True,
            source="live",
            platform=None,
            country=None,
            reason_start=None,
            reason_end=None,
            shuffle=None,
            skipped=None,
            offline=None,
            incognito=None,
        )
        self._pending_inserts.append(row)
        self._remember(track_id, _Entry(played_at, None, "live", row["ms_played"], True))
        self.counts.inserted += 1
        return "inserted"

    def add_archive(self, track_id: int, played_at: int, fields: dict) -> str:
        """fields: ms_played, platform, country, reason_start, reason_end, shuffle, skipped, offline, incognito."""
        self.counts.received += 1
        near = self._near(track_id, played_at)
        for entry in near:
            if entry.source == "archive" and entry.played_at == played_at:
                self.counts.duplicates += 1
                return "duplicate"
        for entry in near:
            if entry.source == "live":
                # Upgrade the live row with the exact archive data.
                update_values = dict(fields, played_at=played_at, source="archive", ms_estimated=False)
                if entry.id is not None:
                    self._pending_updates.append({"_id": entry.id, **update_values})
                else:  # live row still pending in this batch (rare)
                    for pending in self._pending_inserts:
                        if pending["track_id"] == track_id and pending["played_at"] == entry.played_at:
                            pending.update(update_values)
                            break
                entry.source = "archive"
                entry.played_at = played_at  # keeps list order: shift is within the window
                self.counts.merged += 1
                return "merged"
        row = dict(user_id=self.user_id, track_id=track_id, played_at=played_at, source="archive", ms_estimated=False, **fields)
        self._pending_inserts.append(row)
        self._remember(track_id, _Entry(played_at, None, "archive", fields.get("ms_played") or 0, False))
        self.counts.inserted += 1
        return "inserted"

    def flush(self) -> None:
        if self._pending_inserts:
            self.conn.execute(insert(db.plays), self._pending_inserts)
            self._pending_inserts = []
        if self._pending_updates:
            # Group by key set: executemany needs the same columns in each row.
            groups: dict[tuple, list[dict]] = {}
            for u in self._pending_updates:
                groups.setdefault(tuple(sorted(u)), []).append(u)
            p = db.plays
            for keys, rows in groups.items():
                cols = [k for k in keys if k != "_id"]
                stmt = update(p).where(p.c.id == bindparam("_id")).values({c: bindparam("v_" + c) for c in cols})
                self.conn.execute(stmt, [{"_id": r["_id"], **{"v_" + c: r[c] for c in cols}} for r in rows])
            self._pending_updates = []
