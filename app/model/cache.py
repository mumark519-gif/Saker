from __future__ import annotations

import hashlib
import threading
import time
from collections import OrderedDict


class ResponseCache:
    def __init__(self, max_items: int = 256, ttl_seconds: float = 600) -> None:
        self.max_items = max_items
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._items: OrderedDict[str, tuple[float, str]] = OrderedDict()

    def key(self, prompt: str, model: str) -> str:
        digest = hashlib.sha256(f"{model}\n{prompt}".encode("utf-8")).hexdigest()
        return digest

    def get(self, prompt: str, model: str) -> str | None:
        key = self.key(prompt, model)
        now = time.monotonic()
        with self._lock:
            row = self._items.get(key)
            if not row:
                return None
            expires, value = row
            if expires < now:
                self._items.pop(key, None)
                return None
            self._items.move_to_end(key)
            return value

    def put(self, prompt: str, model: str, value: str) -> None:
        key = self.key(prompt, model)
        with self._lock:
            self._items[key] = (time.monotonic() + self.ttl_seconds, value)
            self._items.move_to_end(key)
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)


response_cache = ResponseCache()
