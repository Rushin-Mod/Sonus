"""Listening statistics. Every endpoint takes optional start/end dates (YYYY-MM-DD, inclusive, in your time zone)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import CurrentUser, current_user
from ..services import stats

router = APIRouter(prefix="/api/stats", tags=["stats"])


def _range(user: CurrentUser, start: str | None, end: str | None):
    return stats.make_range(user.timezone, start, end)


@router.get("/summary")
def summary(start: str | None = None, end: str | None = None, user: CurrentUser = Depends(current_user)):
    return stats.summary(user.id, _range(user, start, end))


@router.get("/timeline")
def timeline(
    start: str | None = None,
    end: str | None = None,
    bucket: str = Query("auto", pattern="^(auto|day|week|month)$"),
    user: CurrentUser = Depends(current_user),
):
    return stats.timeline(user.id, _range(user, start, end), bucket)


@router.get("/top/{kind}")
def top(
    kind: str,
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    order: str = Query("plays", pattern="^(plays|time)$"),
    user: CurrentUser = Depends(current_user),
):
    return stats.top(user.id, _range(user, start, end), kind, limit, order)


@router.get("/patterns")
def patterns(start: str | None = None, end: str | None = None, user: CurrentUser = Depends(current_user)):
    return stats.patterns(user.id, _range(user, start, end))


@router.get("/history")
def history(
    start: str | None = None,
    end: str | None = None,
    q: str | None = Query(None, max_length=100),
    before: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(current_user),
):
    return stats.history(user.id, _range(user, start, end), q, before, limit)
