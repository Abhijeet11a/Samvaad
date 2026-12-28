"""Durable public allowances. A provider attempt is never refunded."""
from datetime import datetime, timedelta, timezone
from enum import Enum
import hashlib
import os
import re
import unicodedata

from fastapi import HTTPException
import psycopg

class Grant(Enum):
    UNLIMITED = "unlimited"


UNLIMITED = Grant.UNLIMITED
Access = bool | Grant

UNAVAILABLE = "Generation is unavailable right now. Your script is unchanged."
REPLAY = "This request has already been processed. Check your existing work."
DEFAULTS = {"GUEST_WORDS": "500", "ACCOUNT_WORDS": "3000"}


def connect():
    """Application connections always verify the PostgreSQL server certificate."""
    return psycopg.connect(os.environ["DATABASE_URL"], sslmode="verify-full",
                           sslrootcert="system", gssencmode="disable",
                           connect_timeout=5, options="-cstatement_timeout=5000")


def word_count(text: str) -> int:
    """Letter/number runs with combining marks and internal apostrophes.

    Keep Indic conjuncts together. Count Han ideographs individually, since
    unsegmented Han text would otherwise count as one word for an entire page.
    """
    text = unicodedata.normalize("NFKC", text)
    count = 0
    inside = False
    for i, char in enumerate(text):
        if "\u3400" <= char <= "\u9fff" or "\U00020000" <= char <= "\U000323af":
            count += 1
            inside = False
        elif char.isalnum():
            count += int(not inside)
            inside = True
        elif char in "\u200c\u200d" or unicodedata.category(char).startswith("M"):
            continue
        elif char in "'’" and i + 1 < len(text) and text[i + 1].isalnum():
            continue
        else:
            inside = False
    return count


def _limit(name):
    value = os.getenv(name, DEFAULTS.get(name, ""))
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise ValueError("Invalid allowance")
    return int(value)


def account_limit():
    return _limit("ACCOUNT_WORDS")


def ready() -> bool:
    try:
        for key in ("GUEST_WORDS", "ACCOUNT_WORDS", "GLOBAL_REQUEST_LIMIT"):
            _limit(key)
        with connect() as db:
            db.execute("SELECT used, request_hash, held, created_at FROM word_usage "
                       "JOIN word_requests USING (principal) LIMIT 0")
            return db.execute("SELECT attempts, stopped FROM provider_budget WHERE singleton").fetchone() is not None
    except (psycopg.Error, KeyError, ValueError):
        return False


def _available(db):
    row = db.execute("SELECT attempts, stopped FROM provider_budget WHERE singleton").fetchone()
    return max(0, _limit("GLOBAL_REQUEST_LIMIT") - row[0]) if row and not row[1] else 0


def remaining() -> int:
    try:
        with connect() as db:
            return _available(db)
    except (psycopg.Error, KeyError, ValueError):
        return 0


def reserve() -> bool:
    try:
        limit = _limit("GLOBAL_REQUEST_LIMIT")
        with connect() as db:
            return db.execute("UPDATE provider_budget SET attempts = attempts + 1 "
                              "WHERE singleton AND NOT stopped AND attempts < %s",
                              (limit,)).rowcount == 1
    except (psycopg.Error, KeyError, ValueError):
        return False


def exhausted() -> None:
    try:
        with connect() as db:
            if db.execute("UPDATE provider_budget SET stopped = true WHERE singleton").rowcount != 1:
                raise HTTPException(503, UNAVAILABLE)
    except (psycopg.Error, KeyError, ValueError):
        raise HTTPException(503, UNAVAILABLE) from None


def share_allowance(db, principal, mailbox):
    """Combine historical usage for verified addresses, never account data."""
    if principal == mailbox or not db.execute("SELECT to_regclass('word_pools')").fetchone()[0]:
        return  # Pre-migration, Google-only installation.
    # Rare membership changes serialize against reads, including a first
    # association while either principal is making its first charge.
    db.execute("LOCK TABLE word_pools IN EXCLUSIVE MODE")
    db.execute("""INSERT INTO word_pools (principal, pool) VALUES (%s,%s),(%s,%s)
                  ON CONFLICT DO NOTHING""", (principal, principal, mailbox, mailbox))
    # If a Google account changes address it must not regain a fresh allowance.
    db.execute("""UPDATE word_pools SET pool = (SELECT pool FROM word_pools WHERE principal=%s)
                  WHERE pool = (SELECT pool FROM word_pools WHERE principal=%s)
                  AND pool <> (SELECT pool FROM word_pools WHERE principal=%s)""",
               (principal, mailbox, principal))


def _members(db, principal, signed_in):
    if signed_in and db.execute("SELECT to_regclass('word_pools')").fetchone()[0]:
        db.execute("LOCK TABLE word_pools IN SHARE MODE")
        members = db.execute("""SELECT principal FROM word_pools
                                WHERE pool = (SELECT pool FROM word_pools WHERE principal=%s)
                                ORDER BY principal FOR UPDATE""", (principal,)).fetchall()
        if members:
            return [key for key, in members]
    return [principal]


def _locked_usage(db, principal, signed_in):
    members = _members(db, principal, signed_in)
    return sum(_individual_usage(db, member) for member in members)


def _individual_usage(db, principal):
    row = db.execute("SELECT used FROM word_usage WHERE principal = %s FOR UPDATE", (principal,)).fetchone()
    if not row:
        return 0
    # Only unsettled tool output may be reclaimed after a crash. A late result
    # cannot be delivered once its hold has closed. Keep the replay marker.
    expired = db.execute("""SELECT held FROM word_requests WHERE principal = %s
                            AND held IS NOT NULL AND created_at < now() - interval '15 minutes'""",
                         (principal,)).fetchall()
    if not expired:
        return row[0]
    used = row[0] - sum(amount for amount, in expired)
    db.execute("""UPDATE word_requests SET held = NULL WHERE principal = %s
                  AND held IS NOT NULL AND created_at < now() - interval '15 minutes'""", (principal,))
    db.execute("UPDATE word_usage SET used = %s WHERE principal = %s", (used, principal))
    return used


def status(principal: str, signed_in: bool) -> tuple[int, int]:
    try:
        limit = _limit("ACCOUNT_WORDS" if signed_in else "GUEST_WORDS")
        with connect() as db:
            used = _locked_usage(db, principal, signed_in)
        return max(0, limit - used), limit
    except (psycopg.Error, KeyError, ValueError):
        raise HTTPException(503, UNAVAILABLE) from None


def denied(signed_in):
    if os.getenv("PAUSE_GOOGLE_AUTH") == "1":
        signed_in = True  # Avoid prompting guests to sign in during a pause.
    message = ("This exceeds your remaining free words. Try a shorter selection." if signed_in
               else "This exceeds your guest allowance. Sign in with Google for more free words.")
    return HTTPException(402, message, headers={"X-Samvaad-Quota": "exceeded"})


def _key(request_id):
    if not request_id or len(request_id) > 512:
        raise HTTPException(422, "A request identifier is required.")
    return hashlib.sha256(request_id.encode()).digest()


def _debit(principal, signed_in, request_id, amount, partial):
    if type(amount) is not int or amount < 1:
        raise HTTPException(422, "Choose text to generate.")
    key = _key(request_id)
    try:
        limit = _limit("ACCOUNT_WORDS" if signed_in else "GUEST_WORDS")
        with connect() as db:
            if not _available(db):
                raise HTTPException(503, UNAVAILABLE)
            db.execute("INSERT INTO word_usage (principal) VALUES (%s) ON CONFLICT DO NOTHING",
                       (principal,))
            # Lock this principal before checking replay or remaining words.
            used = _locked_usage(db, principal, signed_in)
            if db.execute("SELECT 1 FROM word_requests WHERE principal = %s AND request_hash = %s",
                          (principal, key)).fetchone():
                raise HTTPException(409, REPLAY)
            if signed_in is not UNLIMITED:
                if partial:
                    amount = min(amount, limit - used)
                if amount <= 0 or used + amount > limit:
                    raise denied(signed_in)
            db.execute("INSERT INTO word_requests (principal, request_hash, held) VALUES (%s,%s,%s)",
                       (principal, key, amount if partial else None))
            # Holds are accounted for until settlement, even for exempt sessions.
            if partial or signed_in is not UNLIMITED:
                db.execute("UPDATE word_usage SET used = used + %s WHERE principal = %s",
                           (amount, principal))
            return amount
    except (psycopg.Error, KeyError, ValueError):
        raise HTTPException(503, UNAVAILABLE) from None


def charge(principal: str, signed_in: Access, request_id: str, text: str, minimum: int = 1) -> None:
    _debit(principal, signed_in, request_id, max(minimum, word_count(text)), False)


def hold(principal: str, signed_in: Access, request_id: str, maximum: int) -> int:
    """Reserve before requesting unknown-length provider output."""
    return _debit(principal, signed_in, request_id, maximum, True)


def settle(principal: str, signed_in: Access, request_id: str, text: str) -> None:
    """Only return output after settlement. Empty text cancels a failed request."""
    actual = max(1, word_count(text)) if text else 0
    key = _key(request_id)
    try:
        with connect() as db:
            db.execute("SELECT used FROM word_usage WHERE principal = %s FOR UPDATE", (principal,))
            row = db.execute("SELECT held FROM word_requests WHERE principal = %s AND request_hash = %s",
                             (principal, key)).fetchone()
            if not row or row[0] is None:
                raise HTTPException(409, REPLAY)
            held = row[0]
            db.execute("UPDATE word_requests SET held = NULL WHERE principal = %s AND request_hash = %s",
                       (principal, key))
            refund = held if signed_in is UNLIMITED else held - actual
            if refund > 0:
                db.execute("UPDATE word_usage SET used = used - %s WHERE principal = %s",
                           (refund, principal))
    except (psycopg.Error, KeyError, ValueError):
        raise HTTPException(503, UNAVAILABLE) from None
    # Finalize oversized outputs before rejecting to prevent double settlement.
    if actual > held:
        raise denied(signed_in)


def dub_month(now=None):
    ist = timezone(timedelta(hours=5, minutes=30))
    return (now or datetime.now(ist)).astimezone(ist).strftime("%Y-%m")


def dub_allowance(principal: str, signed_in: Access, operation=None, *, month=None):
    """Separate monthly counters in the existing pseudonymous usage ledger.

    Exempt jobs retain replay protection and spend two provider attempts,
    but never consume a monthly slot from the shared pool.
    """
    exempt = signed_in is UNLIMITED
    limit = 5 if signed_in else 2
    if exempt and operation is None:
        return 0, 0
    try:
        with connect() as db:
            month = month or dub_month()
            bucket = hashlib.sha256(f"dubs:{month}:{principal}".encode()).hexdigest()
            members = _members(db, principal, signed_in)
            buckets = [hashlib.sha256(f"dubs:{month}:{key}".encode()).hexdigest() for key in members]
            if operation is not None:
                db.execute("INSERT INTO word_usage (principal) VALUES (%s) ON CONFLICT DO NOTHING", (bucket,))
            rows = db.execute("""SELECT used FROM word_usage WHERE principal = ANY(%s)
                                 ORDER BY principal FOR UPDATE""", (buckets,)).fetchall()
            used = sum(row[0] for row in rows)
            if operation is None:
                return max(0, limit - used), limit
            if not db.execute("""INSERT INTO word_requests (principal, request_hash)
                                 VALUES (%s, %s) ON CONFLICT DO NOTHING""",
                              (bucket, _key(str(operation)))).rowcount:
                raise HTTPException(409, REPLAY)
            if not exempt and used >= limit:
                raise HTTPException(402, "No free dubs remain this month.")
            if not db.execute("""UPDATE provider_budget SET attempts = attempts + 2
                                 WHERE singleton AND NOT stopped AND attempts + 2 <= %s""",
                              (_limit("GLOBAL_REQUEST_LIMIT"),)).rowcount:
                raise HTTPException(503, UNAVAILABLE)
            if exempt:
                return 0, 0
            db.execute("UPDATE word_usage SET used = used + 1 WHERE principal = %s", (bucket,))
            return limit - used - 1, limit
    except (psycopg.Error, KeyError, ValueError):
        raise HTTPException(503, UNAVAILABLE) from None

def release_dub(principal, month, operation):
    """Return an unaccepted reservation exactly once. Never refund provider budget or allow replay."""
    bucket = hashlib.sha256(f"dubs:{month}:{principal}".encode()).hexdigest()
    try:
        with connect() as db:
            db.execute("SELECT used FROM word_usage WHERE principal = %s FOR UPDATE", (bucket,))
            if db.execute("""INSERT INTO word_requests (principal, request_hash)
                             SELECT principal, %s FROM word_requests WHERE principal = %s AND request_hash = %s
                             ON CONFLICT DO NOTHING""",
                          (_key(f"release:{operation}"), bucket, _key(str(operation)))).rowcount:
                db.execute("UPDATE word_usage SET used = used - 1 WHERE principal = %s", (bucket,))
    except (psycopg.Error, KeyError, ValueError):
        raise HTTPException(503, UNAVAILABLE) from None
