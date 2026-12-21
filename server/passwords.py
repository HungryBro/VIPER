"""Email and password sign-in (Q287): hashing, and the limit on wrong passwords.

Used while the site has no domain name: Google refuses a redirect to a raw IP address.
"""
import hashlib
import hmac
import secrets
import threading
import time

# About 32 MB and 0.1-0.3 s per hash. The values are stored with each hash, so they can be raised later.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 3
SCRYPT_MAXMEM = 64 * 1024 * 1024

MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 15 * 60


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = _derive(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${key.hex()}"


# Checked when the account does not exist, so the answer takes as long as for a real one.
_NO_ACCOUNT_HASH = hash_password(secrets.token_hex(16))


def verify_password(password: str, stored: str | None) -> bool:
    _, n, r, p, salt, key = (stored or _NO_ACCOUNT_HASH).split("$")
    derived = _derive(password, bytes.fromhex(salt), int(n), int(r), int(p))
    return hmac.compare_digest(derived, bytes.fromhex(key)) and stored is not None


class FailureLimit:
    """Counts password attempts per email; a correct password clears the count.

    shortcut: kept in this process and lost on restart. Move it to the database when the
    backend runs more than one worker.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: dict[str, list[float]] = {}

    def start(self, email: str) -> bool:
        """Count one attempt before it is checked, so parallel requests cannot pass the limit."""
        since = time.monotonic() - FAILURE_WINDOW_SECONDS
        with self._lock:
            self._attempts = {
                key: recent for key, times in self._attempts.items()
                if (recent := [t for t in times if t > since])
            }
            times = self._attempts.setdefault(email, [])
            if len(times) >= MAX_FAILURES:
                return False
            times.append(time.monotonic())
            return True

    def clear(self, email: str | None = None) -> None:
        with self._lock:
            if email is None:
                self._attempts.clear()
            else:
                self._attempts.pop(email, None)


failure_limit = FailureLimit()
