import os
import sqlite3
from pathlib import Path

PRIVATE = Path(__file__).resolve().parents[1] / '.private'
VOICES = tuple(Path(__file__).with_name('personas.txt').read_text().splitlines())
LANGUAGES = tuple(code + '-IN' for code in 'en hi bn ta te gu kn ml mr pa od'.split())
EMOTIONS = ('neutral', 'happy', 'sad', 'angry', 'fear', 'confused', 'lust', 'whisper', 'shout')
SOUNDS = ('none', 'LAUGH', 'CRY', 'SIGH', 'COUGH')


def reserve(check_only=False):
    limit = os.getenv("SAMVAAD_LIVE_REQUESTS", "0")
    if not os.getenv("SARVAM_API_KEY") or limit not in {str(i) for i in range(1, 34)}:
        return False
    PRIVATE.mkdir(exist_ok=True)
    db = sqlite3.connect(PRIVATE / "usage.sqlite")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS requests (at_utc TEXT DEFAULT CURRENT_TIMESTAMP)")
            if db.execute("SELECT count(*) FROM requests").fetchone()[0] >= int(limit):
                return False
            if not check_only:
                db.execute("INSERT INTO requests DEFAULT VALUES")
            return True
    finally:
        db.close()
