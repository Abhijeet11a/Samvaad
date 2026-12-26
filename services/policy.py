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
MAX_LIVE_REQUESTS = 100


def _limit():
    limit = os.getenv("SAMVAAD_LIVE_REQUESTS", "0")
    if not os.getenv("SARVAM_API_KEY") or not (
        1 <= len(limit) <= 3 and limit.isascii() and limit.isdecimal()
        and not limit.startswith("0") and int(limit) <= MAX_LIVE_REQUESTS
    ):
        return None
    return int(limit)


def remaining_requests():
    limit = _limit()
    return _ledger(limit, False) if limit else None


def reserve():
    limit = _limit()
    return bool(limit and _ledger(limit, True))


def _ledger(limit, consume):
    PRIVATE.mkdir(exist_ok=True)
    db = sqlite3.connect(PRIVATE / "usage.sqlite")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS requests (at_utc TEXT DEFAULT CURRENT_TIMESTAMP)")
            remaining = max(0, limit - db.execute("SELECT count(*) FROM requests").fetchone()[0])
            if consume and remaining:
                db.execute("INSERT INTO requests DEFAULT VALUES")
            return remaining
    finally:
        db.close()
