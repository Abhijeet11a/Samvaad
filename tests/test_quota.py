"""No live provider. Use a throwaway schema in an explicit test database."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException

from services import quota

GUEST = "a" * 64
MEMBER = "b" * 64


@pytest.mark.parametrize(("text", "count"), [
    ("नमस्ते भारत। தமிழ் வணக்கம்! ಕನ್ನಡ తెలుగు", 6),
    ("বাংলা ভাষা ગુજરાતી મરાઠી हिंदी", 5),
    ("café cafe\u0301 don’t don't १२३", 5),
    ("مَرْحَبًا بالعالم\u200bHello…world", 4),
    ("שלום — 你好", 3),
    ("\n🎶 … !!!", 0),
    ("एक\u00a0दो\tतीन\nचार", 4),
])
def test_word_count(text, count):
    assert quota.word_count(text) == count


def test_missing_budget_never_opens_provider(monkeypatch):
    monkeypatch.delenv("GLOBAL_REQUEST_LIMIT", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "prepaid")
    assert not quota.ready() and not quota.reserve() and quota.remaining() == 0


def test_database_failure_does_not_fall_back_to_local(monkeypatch):
    import psycopg

    def offline():
        raise psycopg.OperationalError("connection details")

    monkeypatch.setattr(quota, "connect", offline)
    monkeypatch.setenv("GLOBAL_REQUEST_LIMIT", "100")
    assert not quota.ready() and not quota.reserve() and quota.remaining() == 0
    with pytest.raises(HTTPException) as failed:
        quota.charge(GUEST, False, "one", "hello")
    assert failed.value.status_code == 503
    assert "connection details" not in failed.value.detail


@pytest.fixture
def db(monkeypatch):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL required for PostgreSQL tests")
    import psycopg

    schema = "quota_" + uuid4().hex
    migration = (Path(__file__).parents[1] / "migrations/002_quota.sql").read_text()

    def open_test():
        return psycopg.connect(dsn, options=f"-csearch_path={schema}")

    monkeypatch.setattr(quota, "connect", open_test)
    monkeypatch.setenv("GLOBAL_REQUEST_LIMIT", "100")
    monkeypatch.delenv("GUEST_WORDS", raising=False)
    monkeypatch.delenv("ACCOUNT_WORDS", raising=False)
    with psycopg.connect(dsn) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    try:
        with open_test() as conn:
            conn.execute(migration)
        yield migration
    finally:
        with psycopg.connect(dsn) as admin:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def test_boundary_login_and_reapply_migration(db, monkeypatch):
    assert quota.ready()
    quota.charge(GUEST, False, "one", "भारतीय " * 499)
    with pytest.raises(HTTPException) as too_many:
        quota.charge(GUEST, False, "two", "two words")
    assert too_many.value.status_code == 402 and "Google" in too_many.value.detail
    assert too_many.value.headers == {"X-Samvaad-Quota": "exceeded"}
    assert quota.status(GUEST, False) == (1, 500)
    quota.charge(GUEST, False, "last", "🎶")
    with quota.connect() as conn:
        conn.execute(db)
    assert quota.status(GUEST, False) == (0, 500)
    assert quota.status(MEMBER, True) == (3000, 3000)
    monkeypatch.setenv("ACCOUNT_WORDS", "2")
    quota.charge(MEMBER, True, "regen", "one two")
    with pytest.raises(HTTPException) as spent:
        quota.charge(MEMBER, True, "regen-2", "one")
    assert spent.value.status_code == 402 and "Google" not in spent.value.detail
    assert spent.value.headers == {"X-Samvaad-Quota": "exceeded"}


def test_concurrent_replays_and_limit(db, monkeypatch):
    monkeypatch.setenv("GUEST_WORDS", "5")

    def try_charge(key):
        try:
            quota.charge(GUEST, False, key, "hello")
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(6) as pool:
        same = list(pool.map(try_charge, ["same"] * 8))
        different = list(pool.map(try_charge, map(str, range(10))))
    assert same.count(200) == 1 and same.count(409) == 7
    assert different.count(200) == 4 and different.count(402) == 6
    assert quota.status(GUEST, False) == (0, 5)


def test_hold_cannot_overdraw_or_refund_twice(db):
    assert quota.hold(GUEST, False, "draft", 1100) == 500
    assert quota.status(GUEST, False) == (0, 500)
    quota.settle(GUEST, False, "draft", "one two")
    assert quota.status(GUEST, False) == (498, 500)
    with pytest.raises(HTTPException) as replay:
        quota.settle(GUEST, False, "draft", "")
    assert replay.value.status_code == 409
    assert quota.hold(GUEST, False, "overflow", 1) == 1
    with pytest.raises(HTTPException) as excess:
        quota.settle(GUEST, False, "overflow", "one two")
    assert excess.value.status_code == 402
    assert quota.status(GUEST, False) == (497, 500)
    with pytest.raises(HTTPException):
        quota.settle(GUEST, False, "overflow", "")
    assert quota.hold(GUEST, False, "cancel", 497) == 497
    quota.settle(GUEST, False, "cancel", "")
    assert quota.status(GUEST, False) == (497, 500)


def test_global_atomic_and_provider_stop(db, monkeypatch):
    monkeypatch.setenv("GLOBAL_REQUEST_LIMIT", "3")
    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(lambda _: quota.reserve(), range(12))) == 3
    assert quota.remaining() == 0
    monkeypatch.setenv("GLOBAL_REQUEST_LIMIT", "5")
    assert quota.remaining() == 2
    quota.exhausted()
    with quota.connect() as conn:
        conn.execute(db)
    assert quota.remaining() == 0 and not quota.reserve()
    with pytest.raises(HTTPException) as stopped:
        quota.charge(GUEST, False, "no", "hello")
    assert stopped.value.status_code == 503
    assert quota.status(GUEST, False) == (500, 500)


def test_crashed_tool_releases_hold_but_never_replays(db):
    quota.hold(GUEST, False, "crash", 500)
    with quota.connect() as conn:
        conn.execute("UPDATE word_requests SET created_at=now()-interval '16 minutes'")
    assert quota.status(GUEST, False) == (500, 500)
    with pytest.raises(HTTPException):
        quota.settle(GUEST, False, "crash", "late result")
    with pytest.raises(HTTPException):
        quota.hold(GUEST, False, "crash", 500)

@pytest.mark.parametrize("signed,limit", [(False, 2), (True, 5)])
def test_dub_monthly_limit_and_replays(db, signed, limit):
    assert quota.dub_allowance(MEMBER, signed) == (limit, limit)
    op = uuid4()
    quota.dub_allowance(MEMBER, signed, op)
    with pytest.raises(HTTPException) as replay:
        quota.dub_allowance(MEMBER, signed, op)
    assert replay.value.status_code == 409

    def attempt(_):
        try:
            quota.dub_allowance(MEMBER, signed, uuid4())
            return 1
        except HTTPException as exc:
            assert exc.status_code == 402
            return 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(attempt, range(limit + 2))) == limit - 1
    assert quota.remaining() == 100 - 2 * limit
    assert quota.status(MEMBER, bool(signed))[0] == (3000 if signed else 500)
    assert quota.dub_allowance(MEMBER, signed) == (0, limit)


def test_unlimited_dubs_keep_budget_replay_and_ordinary_balance(db, monkeypatch):
    monkeypatch.setenv("GLOBAL_REQUEST_LIMIT", "15")
    quota.dub_allowance(MEMBER, True, uuid4())
    op = uuid4()
    assert quota.dub_allowance(MEMBER, quota.UNLIMITED, op) == (0, 0)
    with pytest.raises(HTTPException) as replay:
        quota.dub_allowance(MEMBER, quota.UNLIMITED, op)
    assert replay.value.status_code == 409
    for _ in range(5):
        quota.dub_allowance(MEMBER, quota.UNLIMITED, uuid4())
    assert quota.dub_allowance(MEMBER, True) == (4, 5)
    with pytest.raises(HTTPException) as stopped:
        quota.dub_allowance(MEMBER, quota.UNLIMITED, uuid4())
    assert stopped.value.status_code == 503 and quota.remaining() == 1


def test_dub_budget_failure_is_atomic(db, monkeypatch):
    monkeypatch.setenv("GLOBAL_REQUEST_LIMIT", "1")
    with pytest.raises(HTTPException) as unavailable:
        quota.dub_allowance(MEMBER, False, uuid4())
    assert unavailable.value.status_code == 503
    assert quota.dub_allowance(MEMBER, False) == (2, 2)
    assert quota.remaining() == 1


def test_dub_month_boundary(db, monkeypatch):
    from datetime import datetime, timezone
    before = datetime(2026, 12, 31, 18, 29, 59, tzinfo=timezone.utc)
    after = before.replace(minute=30, second=0)
    assert quota.dub_month(before) == "2026-12"
    assert quota.dub_month(after) == "2027-01"
    monkeypatch.setattr(quota, "dub_month", lambda: "2026-12")
    assert quota.dub_allowance(GUEST, False, uuid4()) == (1, 2)
    monkeypatch.setattr(quota, "dub_month", lambda: "2027-01")
    assert quota.dub_allowance(GUEST, False) == (2, 2)
    assert quota.remaining() == 98


def test_dub_rejection_releases_only_allowance_once(db):
    operation = uuid4()
    month = quota.dub_month()
    quota.dub_allowance(GUEST, False, operation)
    for _ in range(2):
        quota.release_dub(GUEST, month, operation)
    assert quota.dub_allowance(GUEST, False) == (2, 2)
    assert quota.remaining() == 98
    with pytest.raises(HTTPException) as replay:
        quota.dub_allowance(GUEST, False, operation)
    assert replay.value.status_code == 409
