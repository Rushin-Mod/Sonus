import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DATABASE_URL"] = "sqlite://"  # in-memory, fresh per test session
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-sonus-tests-only")
os.environ["SYNC_INTERVAL_MINUTES"] = "0"
sys.path.insert(0, str(ROOT / "backend"))

import pytest  # noqa: E402
from sqlalchemy import delete  # noqa: E402


@pytest.fixture()
def conn():
    from sonus import db

    db.metadata.create_all(db.engine)
    with db.connect() as c:
        for table in reversed(db.metadata.sorted_tables):
            c.execute(delete(table))
        c.execute(db.users.insert().values(id=1, spotify_id="u1", timezone="Asia/Kolkata", created_at=0))
    with db.connect() as c:
        yield c
