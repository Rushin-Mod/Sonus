"""Listening statistics for one user.

Ranking queries run in SQL. Anything grouped by time (days, weeks, the
weekday/hour heatmap, streaks) is grouped in Python in the user's own time
zone, so "Monday 8 AM" and "today" mean what the listener expects, the
same way on SQLite and Postgres.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, case, desc, distinct, func, or_, select

from .. import db
from . import enrich


# --- Range --------------------------------------------------------------------

@dataclass(frozen=True)
class Range:
    tz: ZoneInfo
    start: date | None
    end: date | None  # inclusive

    @property
    def start_ms(self) -> int | None:
        return _local_midnight_ms(self.start, self.tz) if self.start else None

    @property
    def end_ms(self) -> int | None:
        return _local_midnight_ms(self.end + timedelta(days=1), self.tz) if self.end else None

    def where(self, column):
        conditions = []
        if self.start_ms is not None:
            conditions.append(column >= self.start_ms)
        if self.end_ms is not None:
            conditions.append(column < self.end_ms)
        return and_(*conditions) if conditions else and_(True)

    def previous(self) -> "Range | None":
        if not (self.start and self.end):
            return None
        days = (self.end - self.start).days + 1
        return Range(self.tz, self.start - timedelta(days=days), self.start - timedelta(days=1))


def _local_midnight_ms(d: date, tz: ZoneInfo) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=tz).timestamp() * 1000)


def get_tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def make_range(tz_name: str | None, start: str | None, end: str | None) -> Range:
    def parse(value: str | None, label: str) -> date | None:
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"{label} must be a date like 2026-12-31.") from exc

    s, e = parse(start, "start"), parse(end, "end")
    if s and e and s > e:
        raise ValueError("start must be on or before end.")
    return Range(get_tz(tz_name), s, e)


def _local(ms: int, tz: ZoneInfo) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz)


p, t, a = db.plays, db.tracks, db.artists


# --- Summary --------------------------------------------------------------------

def summary(user_id: int, rng: Range) -> dict:
    with db.connect() as conn:
        current = _summary(conn, user_id, rng)
        prev_range = rng.previous()
        previous = _summary(conn, user_id, prev_range) if prev_range else None
    current["previous"] = (
        {k: previous[k] for k in ("plays", "ms_played", "unique_tracks", "unique_artists", "skip_rate")} if previous else None
    )
    return current


def _summary(conn, user_id: int, rng: Range) -> dict:
    base = and_(p.c.user_id == user_id, rng.where(p.c.played_at))
    row = conn.execute(
        select(
            func.count().label("plays"),
            func.coalesce(func.sum(p.c.ms_played), 0).label("ms"),
            func.count(distinct(p.c.track_id)).label("tracks"),
            func.min(p.c.played_at).label("first"),
            func.max(p.c.played_at).label("last"),
            func.sum(case((p.c.skipped.is_(True), 1), else_=0)).label("skips"),
            func.sum(case((p.c.skipped.is_not(None), 1), else_=0)).label("known"),
            func.sum(case((p.c.ms_estimated.is_(True), 1), else_=0)).label("estimated"),
        ).where(base)
    ).one()
    artists_n = conn.execute(
        select(func.count(distinct(t.c.artist_id))).select_from(p.join(t, t.c.id == p.c.track_id)).where(base)
    ).scalar()
    albums_n = conn.execute(
        select(func.count()).select_from(
            select(t.c.album_name, t.c.artist_id).select_from(p.join(t, t.c.id == p.c.track_id)).where(base).group_by(t.c.album_name, t.c.artist_id).subquery()
        )
    ).scalar()
    days_active = len({_local(ms, rng.tz).date() for (ms,) in conn.execute(select(p.c.played_at).where(base))}) if row.plays else 0
    known = row.known or 0
    return {
        "plays": row.plays,
        "ms_played": int(row.ms),
        "hours": round(int(row.ms) / 3_600_000, 1),
        "unique_tracks": row.tracks,
        "unique_artists": artists_n,
        "unique_albums": albums_n,
        "skip_rate": round((row.skips or 0) / known, 4) if known else None,
        "days_active": days_active,
        "avg_ms_per_active_day": int(row.ms) // days_active if days_active else 0,
        "estimated_plays": row.estimated or 0,
        "first_played_at": row.first,
        "last_played_at": row.last,
    }


# --- Timeline -----------------------------------------------------------------

def timeline(user_id: int, rng: Range, bucket: str = "auto") -> dict:
    with db.connect() as conn:
        rows = conn.execute(
            select(p.c.played_at, p.c.ms_played).where(p.c.user_id == user_id, rng.where(p.c.played_at)).order_by(p.c.played_at)
        ).all()
    if not rows:
        return {"bucket": "day", "points": []}
    first = rng.start or _local(rows[0].played_at, rng.tz).date()
    last = rng.end or _local(rows[-1].played_at, rng.tz).date()
    span = (last - first).days + 1
    if bucket == "auto":
        bucket = "day" if span <= 92 else "week" if span <= 550 else "month"

    def key(d: date) -> date:
        if bucket == "week":
            return d - timedelta(days=d.weekday())
        if bucket == "month":
            return d.replace(day=1)
        return d

    agg: dict[date, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        k = key(_local(r.played_at, rng.tz).date())
        agg[k][0] += 1
        agg[k][1] += r.ms_played

    # Emit every bucket, including empty ones, so gaps are visible.
    points, cursor = [], key(first)
    while cursor <= last:
        plays_n, ms = agg.get(cursor, (0, 0))
        points.append({"date": cursor.isoformat(), "plays": plays_n, "ms_played": ms})
        if bucket == "day":
            cursor += timedelta(days=1)
        elif bucket == "week":
            cursor += timedelta(days=7)
        else:
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
    return {"bucket": bucket, "points": points}


# --- Rankings -------------------------------------------------------------------

def top(user_id: int, rng: Range, kind: str, limit: int = 50, order: str = "plays") -> list[dict]:
    base = and_(p.c.user_id == user_id, rng.where(p.c.played_at))
    plays_col = func.count().label("plays")
    ms_col = func.coalesce(func.sum(p.c.ms_played), 0).label("ms_played")
    sort = (desc(ms_col), desc(plays_col)) if order == "time" else (desc(plays_col), desc(ms_col))

    with db.connect() as conn:
        if kind == "tracks":
            q = (
                select(
                    t.c.id, t.c.name, t.c.spotify_id, t.c.album_name, t.c.image_url, t.c.image_url_small, t.c.enriched_at,
                    a.c.id.label("artist_id"), a.c.name.label("artist_name"), plays_col, ms_col,
                )
                .select_from(p.join(t, t.c.id == p.c.track_id).join(a, a.c.id == t.c.artist_id))
                .where(base)
                .group_by(t.c.id, a.c.id)
                .order_by(*sort)
                .limit(limit)
            )
            rows = conn.execute(q).all()
            items = [
                {
                    "id": r.id, "name": r.name, "artist": r.artist_name, "artist_id": r.artist_id, "album": r.album_name,
                    "image": r.image_url_small or r.image_url, "image_large": r.image_url,
                    "url": f"https://open.spotify.com/track/{r.spotify_id}", "plays": r.plays, "ms_played": int(r.ms_played),
                }
                for r in rows
            ]
            missing_tracks = [r.id for r in rows if enrich.needs_enrichment(r.image_url, r.enriched_at)]
            missing_artists: list[int] = []
        elif kind == "artists":
            q = (
                select(a.c.id, a.c.name, a.c.spotify_id, a.c.image_url, a.c.image_url_small, a.c.enriched_at, plays_col, ms_col,
                       func.count(distinct(t.c.id)).label("tracks"))
                .select_from(p.join(t, t.c.id == p.c.track_id).join(a, a.c.id == t.c.artist_id))
                .where(base)
                .group_by(a.c.id)
                .order_by(*sort)
                .limit(limit)
            )
            rows = conn.execute(q).all()
            items = [
                {
                    "id": r.id, "name": r.name, "image": r.image_url_small or r.image_url, "image_large": r.image_url,
                    "url": f"https://open.spotify.com/artist/{r.spotify_id}" if r.spotify_id else None,
                    "plays": r.plays, "ms_played": int(r.ms_played), "tracks": r.tracks,
                }
                for r in rows
            ]
            missing_tracks = []
            missing_artists = [r.id for r in rows if enrich.needs_enrichment(r.image_url, r.enriched_at)]
        elif kind == "albums":
            q = (
                select(
                    t.c.album_name, a.c.id.label("artist_id"), a.c.name.label("artist_name"),
                    func.max(t.c.image_url).label("image_url"), func.max(t.c.image_url_small).label("image_url_small"),
                    func.max(t.c.album_spotify_id).label("album_sid"), func.min(t.c.id).label("sample_track"),
                    plays_col, ms_col, func.count(distinct(t.c.id)).label("tracks"),
                )
                .select_from(p.join(t, t.c.id == p.c.track_id).join(a, a.c.id == t.c.artist_id))
                .where(base, t.c.album_name.is_not(None))
                .group_by(t.c.album_name, a.c.id)
                .order_by(*sort)
                .limit(limit)
            )
            rows = conn.execute(q).all()
            items = [
                {
                    "id": f"{r.artist_id}:{r.album_name}", "name": r.album_name, "artist": r.artist_name, "artist_id": r.artist_id,
                    "image": r.image_url_small or r.image_url, "image_large": r.image_url,
                    "url": f"https://open.spotify.com/album/{r.album_sid}" if r.album_sid else None,
                    "plays": r.plays, "ms_played": int(r.ms_played), "tracks": r.tracks,
                }
                for r in rows
            ]
            missing_tracks = [r.sample_track for r in rows if not r.image_url]
            missing_artists = []
        else:
            raise ValueError("kind must be tracks, artists or albums.")

    if missing_tracks or missing_artists:
        enrich.request(user_id, track_ids=missing_tracks, artist_ids=missing_artists)
    return items


# --- Patterns ---------------------------------------------------------------------

def _platform(name: str | None) -> str:
    n = (name or "").lower()
    if not n:
        return "Unknown"
    for needle, label in (
        ("android", "Android"), ("ios", "iPhone & iPad"), ("iphone", "iPhone & iPad"), ("ipad", "iPhone & iPad"),
        ("windows", "Windows"), ("os x", "Mac"), ("osx", "Mac"), ("macos", "Mac"), ("web", "Web player"),
        ("cast", "Cast & speakers"), ("sonos", "Cast & speakers"), ("speaker", "Cast & speakers"),
        ("tv", "TV"), ("playstation", "Console"), ("xbox", "Console"), ("car", "Car"), ("linux", "Linux"),
        ("spotify_api", "Live sync"),
    ):
        if needle in n:
            return label
    return "Other"


def patterns(user_id: int, rng: Range) -> dict:
    with db.connect() as conn:
        rows = conn.execute(
            select(p.c.played_at, p.c.ms_played, p.c.skipped, p.c.platform, p.c.shuffle, p.c.reason_start, p.c.source)
            .where(p.c.user_id == user_id, rng.where(p.c.played_at))
            .order_by(p.c.played_at)
        ).all()

    heat_ms = [[0] * 24 for _ in range(7)]
    heat_plays = [[0] * 24 for _ in range(7)]
    hour_skips = [[0, 0] for _ in range(24)]
    days: set[date] = set()
    platforms: Counter = Counter()
    shuffle_known = shuffle_on = 0
    starts: Counter = Counter()

    for r in rows:
        dt = _local(r.played_at, rng.tz)
        heat_ms[dt.weekday()][dt.hour] += r.ms_played
        heat_plays[dt.weekday()][dt.hour] += 1
        days.add(dt.date())
        if r.skipped is not None:
            hour_skips[dt.hour][1] += 1
            if r.skipped:
                hour_skips[dt.hour][0] += 1
        if r.source == "archive":
            platforms[_platform(r.platform)] += r.ms_played
        if r.shuffle is not None:
            shuffle_known += 1
            shuffle_on += bool(r.shuffle)
        if r.reason_start:
            starts[r.reason_start] += 1

    longest = current = 0
    best_end = None
    if days:
        ordered = sorted(days)
        run = 1
        longest, best_end = 1, ordered[0]
        for prev, cur in zip(ordered, ordered[1:]):
            run = run + 1 if (cur - prev).days == 1 else 1
            if run > longest:
                longest, best_end = run, cur
        today = datetime.now(rng.tz).date()
        anchor = rng.end if rng.end and rng.end < today else today
        d = anchor if anchor in days else anchor - timedelta(days=1)
        while d in days:
            current += 1
            d -= timedelta(days=1)

    total_ms = sum(platforms.values()) or 1
    peak = max(((h, d) for d in range(7) for h in range(24)), key=lambda hd: heat_ms[hd[1]][hd[0]], default=None)
    return {
        "heatmap": {"ms_played": heat_ms, "plays": heat_plays},
        "peak": {"weekday": peak[1], "hour": peak[0]} if rows and peak else None,
        "hourly_skip_rate": [round(s / n, 4) if n else None for s, n in hour_skips],
        "streak": {
            "current": current,
            "longest": longest,
            "longest_ended": best_end.isoformat() if best_end else None,
        },
        "platforms": [
            {"name": name, "ms_played": ms, "share": round(ms / total_ms, 4)} for name, ms in platforms.most_common(6)
        ],
        "shuffle_share": round(shuffle_on / shuffle_known, 4) if shuffle_known else None,
        "start_reasons": dict(starts.most_common(6)),
    }


# --- History ----------------------------------------------------------------------

def history(user_id: int, rng: Range, q: str | None, before: int | None, limit: int = 50) -> dict:
    conditions = [p.c.user_id == user_id, rng.where(p.c.played_at)]
    if before:
        conditions.append(p.c.played_at < before)
    if q:
        like = f"%{q.strip().lower()}%"
        conditions.append(or_(func.lower(t.c.name).like(like), func.lower(a.c.name).like(like), func.lower(t.c.album_name).like(like)))
    with db.connect() as conn:
        rows = conn.execute(
            select(
                p.c.id, p.c.played_at, p.c.ms_played, p.c.ms_estimated, p.c.skipped, p.c.source, p.c.platform,
                t.c.id.label("track_id"), t.c.name, t.c.spotify_id, t.c.album_name, t.c.image_url_small, t.c.image_url, t.c.enriched_at,
                a.c.name.label("artist"),
            )
            .select_from(p.join(t, t.c.id == p.c.track_id).join(a, a.c.id == t.c.artist_id))
            .where(*conditions)
            .order_by(desc(p.c.played_at), desc(p.c.id))
            .limit(limit + 1)
        ).all()
    more = len(rows) > limit
    rows = rows[:limit]
    missing = list({r.track_id for r in rows if enrich.needs_enrichment(r.image_url, r.enriched_at)})[:20]
    if missing:
        enrich.request(user_id, track_ids=missing)
    return {
        "items": [
            {
                "id": r.id, "played_at": r.played_at, "ms_played": r.ms_played, "estimated": bool(r.ms_estimated),
                "skipped": r.skipped, "source": r.source, "platform": _platform(r.platform) if r.platform else None,
                "track": r.name, "artist": r.artist, "album": r.album_name,
                "image": r.image_url_small or r.image_url, "url": f"https://open.spotify.com/track/{r.spotify_id}",
            }
            for r in rows
        ],
        "next_before": rows[-1].played_at if more and rows else None,
    }
