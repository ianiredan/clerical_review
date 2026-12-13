"""One-use tab handoffs for browser reloads. No credentials or records in URLs."""
from collections import OrderedDict
from copy import copy
from dataclasses import dataclass
from hashlib import sha256
import secrets
from threading import Lock
import time

from .workflow import Review


@dataclass
class Tab:
    review: Review
    drafts: dict
    only_changes: bool
    expires: float


class TabSessions:
    """Process-local, bounded by time and tab count. Only a token lives in sessionStorage."""

    def __init__(self, *, clock=time.monotonic, ttl=3600, limit=64):
        self.clock = clock
        self.ttl = ttl
        self.limit = limit
        self._tabs = OrderedDict()
        self._lock = Lock()

    @staticmethod
    def _id(token):
        return sha256(token.encode()).digest()

    def _prune(self):
        now = self.clock()
        while self._tabs and next(iter(self._tabs.values())).expires <= now:
            self._tabs.popitem(last=False)

    def save(self, token, review, drafts, only_changes):
        """Refresh a tab checkpoint without copying its immutable queue or membership index."""
        with self._lock:
            self._prune()
            if not token or self._id(token) not in self._tabs:
                token = secrets.token_hex(32)
            key = self._id(token)
            self._tabs[key] = Tab(copy(review), drafts.copy(), only_changes, self.clock() + self.ttl)
            self._tabs.move_to_end(key)
            while len(self._tabs) > self.limit:
                self._tabs.popitem(last=False)
            return token

    def take(self, token, store):
        if not isinstance(token, str) or len(token) != 64:
            return None
        with self._lock:
            self._prune()
            tab = self._tabs.pop(self._id(token), None)
        if not tab:
            return None
        previous = tab.review.store
        if previous.path.resolve() != store.path.resolve():
            return None
        with store.connection() as db:
            if not previous.authorized(db):
                return None
        # Transfer the tab's lease identity. A stale Streamlit connection loses access.
        store.actor, store.role = previous.actor, previous.role
        store.credential, store.import_key = previous.credential, previous.import_key
        store.session = previous.session
        previous.invalidate()
        tab.review.store = store
        tab.review.refresh()
        tab.review.notice = ""
        return tab

    def discard(self, token):
        if token:
            with self._lock:
                self._tabs.pop(self._id(token), None)


tabs = TabSessions()
