import threading
from datetime import timedelta

MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)
LOCKOUT = timedelta(minutes=10)


class LoginLimiter:
    """Counts failed logins per key (an email address) and locks it for a short time."""

    def __init__(self):
        self._lock = threading.Lock()
        self._failures = {}
        self._locked_until = {}

    def retry_after(self, key, now):
        """How long the key stays locked, or None if it can try now."""
        with self._lock:
            until = self._locked_until.get(key)
            if until and now < until:
                return until - now
            if until:
                del self._locked_until[key]
            return None

    def record_failure(self, key, now):
        with self._lock:
            recent = [t for t in self._failures.get(key, []) if now - t < FAILURE_WINDOW]
            recent.append(now)
            if len(recent) >= MAX_FAILURES:
                self._locked_until[key] = now + LOCKOUT
                self._failures.pop(key, None)
            else:
                self._failures[key] = recent

    def record_success(self, key):
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def clear(self):
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()


limiter = LoginLimiter()


def login_key(email: str) -> str:
    """Case and spacing don't create a new key, so one account has one counter."""
    return (email or "").strip().lower()