"""One-use tab handoffs for browser reloads. No credentials or records in URLs."""
from collections import OrderedDict
from copy import copy
from dataclasses import dataclass
from hashlib import sha256
import secrets
from threading import Lock
import time

from .database import current_publication
from .store import SQLiteStore
from .workflow import Review


@dataclass
class Tab:
    store: SQLiteStore
    review: Review | None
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

    def save(self, token, review, drafts, only_changes, *, store=None):
        """Keep a tab signed in even before the user has selected a shared queue."""
        store = review.store if review else store
        with self._lock:
            self._prune()
            if not token or self._id(token) not in self._tabs:
                token = secrets.token_hex(32)
            key = self._id(token)
            self._tabs[key] = Tab(store, copy(review), drafts.copy(), only_changes,
                                  self.clock() + self.ttl)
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
        previous = tab.store
        if previous.path.resolve() != store.path.resolve():
            return None
        with store.connection() as db:
            if not previous.authorized(db):
                return None
            if tab.review and tab.review.queue.publication is not None:
                if current_publication(db, tab.review.queue) is None:
                    # A withdrawn queue must not be restored from a browser checkpoint.
                    tab.review, tab.drafts, tab.only_changes = None, {}, False
        # Transfer the tab's lease identity. A stale Streamlit connection loses access.
        store.actor, store.role = previous.actor, previous.role
        store.credential, store.import_key = previous.credential, previous.import_key
        store.session = previous.session
        store.publications = previous.publications.copy()
        previous.invalidate()
        tab.store = store
        if tab.review:
            tab.review.store = store
            tab.review.refresh()
            tab.review.notice = ""
        return tab

    def discard(self, token):
        if token:
            with self._lock:
                self._tabs.pop(self._id(token), None)


tabs = TabSessions()
