import hashlib
import os
import sqlite3
from pathlib import Path

PRIVATE = Path(__file__).resolve().parents[1] / '.private'
VOICES = tuple(Path(__file__).with_name('personas.txt').read_text().splitlines())
LANGUAGES = tuple(code + '-IN' for code in 'en hi bn ta te gu kn ml mr pa od'.split())
EMOTIONS = ('neutral', 'happy', 'sad', 'angry', 'fear', 'confused', 'lust', 'whisper', 'shout')
SOUNDS = ('none', 'LAUGH', 'CRY', 'SIGH', 'COUGH')


# Lifetime ceiling for this local preview. A missing or malformed opt-in
# disables external processing. Raising the cap never clears past attempts.
MAX_LIVE_REQUESTS = 150


# Only studio.py sets this inside a process bound to IPv4 loopback.
loopback = False
hosted = False
EXHAUSTED = "Sarvam credits are exhausted. Completed recordings remain in this session."


def _limit():
    limit = os.getenv("SAMVAAD_LIVE_REQUESTS", "0")
    if (limit == "prepaid" and loopback and os.getenv("SAMVAAD_SERVICE_TOKEN")
            and os.getenv("SARVAM_API_KEY")):
        return float("inf")  # No local ceiling. Never an estimate of provider credits.
    if not os.getenv("SARVAM_API_KEY") or not (
        1 <= len(limit) <= 3 and limit.isascii() and limit.isdecimal()
        and not limit.startswith("0") and int(limit) <= MAX_LIVE_REQUESTS
    ):
        return None
    return int(limit)


def remaining_requests():
    if hosted:
        from services import quota
        return quota.remaining()
    limit = _limit()
    return _ledger(limit, False) if limit else None


def reserve():
    if hosted:
        from services import quota
        return quota.reserve()
    limit = _limit()
    return bool(limit and _ledger(limit, True))


def exhausted():
    if hosted:
        from services import quota
        quota.exhausted()
    elif _limit() == float("inf"):
        _ledger(float("inf"), False, stop=True)
    return EXHAUSTED


def _ledger(limit, consume, stop=False):
    PRIVATE.mkdir(exist_ok=True)
    db = sqlite3.connect(PRIVATE / "usage.sqlite")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS requests (at_utc TEXT DEFAULT CURRENT_TIMESTAMP)")
            if limit == float("inf"):
                # Share a 402 across workers until a deliberate launcher restart.
                run = hashlib.sha256(os.environ["SAMVAAD_SERVICE_TOKEN"].encode()).hexdigest()
                db.execute("CREATE TABLE IF NOT EXISTS exhausted_runs (run TEXT PRIMARY KEY)")
                if stop:
                    db.execute("INSERT OR IGNORE INTO exhausted_runs VALUES (?)", (run,))
                if db.execute("SELECT 1 FROM exhausted_runs WHERE run=?", (run,)).fetchone():
                    return 0
                remaining = limit
            else:
                remaining = max(0, limit - db.execute("SELECT count(*) FROM requests").fetchone()[0])
            if consume and remaining:
                db.execute("INSERT INTO requests DEFAULT VALUES")
            return remaining
    finally:
        db.close()
