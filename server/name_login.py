"""Sign-in by account name (Q287, Q288), for a site opened by IP address, where Google cannot be used.

An ordinary user types a name nobody else has and is let in without a password. The browser that
created the name keeps a signed cookie, so its owner can come back after signing out; anywhere
else the name counts as taken. An account with a password, such as "admin", asks for it instead.
"""
import hashlib
import hmac
import secrets
import threading
import time
import unicodedata

from fastapi import Request, Response
from itsdangerous import BadData, URLSafeTimedSerializer

from .config import settings

ADMIN_NAME = "admin"

# About 32 MB and 0.1-0.3 s per hash. The values are stored with each hash, so they can be raised later.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 3
SCRYPT_MAXMEM = 64 * 1024 * 1024

MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 15 * 60

OWNED_COOKIE = "viper_names"
OWNED_MAX_AGE = 365 * 24 * 60 * 60
OWNED_MAX_ACCOUNTS = 50  # a shared lab computer; the oldest is forgotten first


def name_key(name: str) -> str:
    """The form two names are compared in: "Somchai  J" and "somchai j" are the same name."""
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def name_subject(name: str) -> str:
    return f"name:{name_key(name)}"  # users.provider_subject is unique, so two accounts cannot share a name


def name_email(name: str) -> str:
    """users.email is required and unique; nothing is ever sent to it."""
    return f"{name_key(name)}@viper.local"


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = _derive(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, key = stored.split("$")
    return hmac.compare_digest(_derive(password, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(key))


class FailureLimit:
    """Counts password attempts per account; a correct password clears the count.

    shortcut: kept in this process and lost on restart. Move it to the database when the
    backend runs more than one worker.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: dict[int, list[float]] = {}

    def start(self, user_id: int) -> bool:
        """Count one attempt before it is checked, so parallel requests cannot pass the limit."""
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._attempts.get(user_id, []) if t > now - FAILURE_WINDOW_SECONDS]
            allowed = len(recent) < MAX_FAILURES
            self._attempts[user_id] = [*recent, now] if allowed else recent
            return allowed

    def clear(self, user_id: int | None = None) -> None:
        with self._lock:
            if user_id is None:
                self._attempts.clear()
            else:
                self._attempts.pop(user_id, None)


failure_limit = FailureLimit()

_owned_signer = URLSafeTimedSerializer(settings.session_secret, salt="viper-owned-names")


def owned_accounts(request: Request) -> list[int]:
    """Ids of the accounts this browser created."""
    try:
        return _owned_signer.loads(request.cookies.get(OWNED_COOKIE, ""), max_age=OWNED_MAX_AGE)
    except BadData:
        return []


def remember_account(request: Request, response: Response, user_id: int) -> None:
    ids = [i for i in owned_accounts(request) if i != user_id][-(OWNED_MAX_ACCOUNTS - 1):]
    response.set_cookie(
        OWNED_COOKIE,
        _owned_signer.dumps([*ids, user_id]),
        max_age=OWNED_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.backend_url.startswith("https://"),
        path="/api/auth",
    )
