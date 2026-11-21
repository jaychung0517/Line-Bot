"""Bounded server-only prefetch for verified Supabase Private Storage PNGs.

Never send the reveal bytes to Streamlit/browser before the user asks to reveal.
Only this module's fetcher (fetch_private_image) can add an image to the cache:
that fetcher checks SHA256 and the PNG signature before returning bytes.

No Streamlit calls are performed in background threads.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import RLock
from time import monotonic

from private_storage_source import fetch_private_image

MAX_WORKERS = 2
MAX_PENDING = 4
MAX_IMAGES = 40
MAX_CACHE_BYTES = 32 * 1024 * 1024
CACHE_TTL_SEC = 3600


class PrivateImagePrefetcher:
    """Small, thread-safe, process-local, authenticated PNG cache."""

    def __init__(self, fetcher=fetch_private_image):
        self._fetch = fetcher
        self._pool = ThreadPoolExecutor(max_workers=MAX_WORKERS,
                                        thread_name_prefix="kline-private-png")
        self._lock = RLock()
        self._cache = OrderedDict()
        self._futures = {}
        self._cache_bytes = 0

    @staticmethod
    def _cache_key(url, key, bucket, path, expected_sha):
        # Never retain or display the raw credential in cache dictionary keys.
        secret_fingerprint = sha256(key.encode("utf-8")).digest()
        return (url, secret_fingerprint, bucket, path, expected_sha)

    def _trim_locked(self):
        now = monotonic()
        for k, (t, data) in list(self._cache.items()):
            if now - t >= CACHE_TTL_SEC:
                self._cache.pop(k)
                self._cache_bytes -= len(data)
        while (len(self._cache) > MAX_IMAGES or
               self._cache_bytes > MAX_CACHE_BYTES):
            _, (_, old) = self._cache.popitem(last=False)
            self._cache_bytes -= len(old)

    def _remember_locked(self, k, data):
        if not isinstance(data, bytes):
            raise ValueError("未驗證的圖片資料不可儲存")
        if k in self._cache:
            _, prev = self._cache.pop(k)
            self._cache_bytes -= len(prev)
        # Oversized responses are never kept in the process cache.
        if len(data) > MAX_CACHE_BYTES:
            return
        self._cache[k] = (monotonic(), data)
        self._cache_bytes += len(data)
        self._trim_locked()

    def _reap_locked(self):
        for k, fut in list(self._futures.items()):
            if not fut.done():
                continue
            del self._futures[k]
            try:
                self._remember_locked(k, fut.result())
            except Exception:
                # Failed prefetch never becomes a positive cache entry.
                # The foreground request will see its real failure.
                pass

    def prefetch(self, url, key, bucket, path, expected_sha):
        """Best-effort, non-blocking server fetch. Never renders an image."""
        k = self._cache_key(url, key, bucket, path, expected_sha)
        with self._lock:
            self._reap_locked()
            self._trim_locked()
            if k in self._cache:
                return True
            if k in self._futures:
                return True
            if len(self._futures) >= MAX_PENDING:
                return False
            self._futures[k] = self._pool.submit(
                self._fetch, url, key, bucket, path, expected_sha)
            return True

    def get(self, url, key, bucket, path, expected_sha):
        """Foreground access: always return SHA-verified bytes or raise.

        If a prefetch is in flight, await it rather than downloading twice.
        Without a prefetch, fetch directly, so a slow queued background request
        cannot delay a currently visible image.
        """
        k = self._cache_key(url, key, bucket, path, expected_sha)
        with self._lock:
            self._reap_locked()
            self._trim_locked()
            if k in self._cache:
                _, data = self._cache[k]
                self._cache.move_to_end(k)
                return data, True
            fut = self._futures.get(k)

        if fut is not None:
            try:
                data = fut.result()
            except Exception:
                with self._lock:
                    if self._futures.get(k) is fut:
                        del self._futures[k]
                raise
        else:
            data = self._fetch(url, key, bucket, path, expected_sha)

        with self._lock:
            if self._futures.get(k) is fut and fut is not None:
                del self._futures[k]
            self._remember_locked(k, data)
        return data, False

    def shutdown(self):
        """Only used by offline tests, never called on an active Streamlit app."""
        self._pool.shutdown(wait=True, cancel_futures=True)
