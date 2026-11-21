"""Offline tests for private, SHA-checked, bounded background image prefetch."""
import hashlib
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from image_prefetch import (
    MAX_CACHE_BYTES, MAX_IMAGES, MAX_PENDING, PrivateImagePrefetcher,
)
from private_storage_source import BUCKET_NAME, fetch_private_image

URL = "https://project.supabase.co"
SECRET = "sb_secret_TEST_DO_NOT_DEPLOY"
PNG = b"\x89PNG\r\n\x1a\n" + b"test image bytes"


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def args(name="blind"):
    return (URL, SECRET, BUCKET_NAME, "packs/pilot/blind/" + name + ".png", sha(PNG))


class PrivatePrefetchTests(unittest.TestCase):
    def test_prefetch_never_returns_image_and_click_uses_warmed_bytes(self):
        finished = threading.Event()
        fetched = []
        def fetcher(url, key, bucket, path, expected_sha):
            fetched.append(path)
            finished.set()
            return PNG

        pre = PrivateImagePrefetcher(fetcher=fetcher)
        try:
            self.assertTrue(pre.prefetch(*args()))
            self.assertTrue(finished.wait(2))
            # Wait for the worker to fully finish before checking the cache.
            # This avoids an artificial test race on the final return.
            worker = next(iter(pre._futures.values()))
            self.assertEqual(worker.result(timeout=2), PNG)
            # Prefetch exposes a boolean only; the caller hasn't received PNG.
            image, hit = pre.get(*args())
            self.assertEqual(image, PNG)
            self.assertTrue(hit)
            self.assertEqual(len(fetched), 1)
            second, cached = pre.get(*args())
            self.assertEqual(second, PNG)
            self.assertTrue(cached)
            self.assertEqual(len(fetched), 1)
        finally:
            pre.shutdown()

    def test_same_image_with_another_secret_never_shares_cache(self):
        calls = []
        def fetcher(url, key, bucket, path, expected_sha):
            calls.append(key)
            return PNG
        pre = PrivateImagePrefetcher(fetcher=fetcher)
        try:
            pre.get(*args())
            secret2 = list(args())
            secret2[1] = "sb_secret_ANOTHER_KEY"
            pre.get(*secret2)
            self.assertEqual(len(calls), 2)
            self.assertEqual(pre._cache_bytes, 2 * len(PNG))
            self.assertNotIn(SECRET, repr(list(pre._cache.keys())))
        finally:
            pre.shutdown()

    def test_sha_failure_is_not_cached(self):
        data = PNG + b"corrupt"
        calls = []
        with mock.patch("private_storage_source._bytes", side_effect=
                        lambda *a: (calls.append(1), data)[1]):
            pre = PrivateImagePrefetcher(fetcher=fetch_private_image)
            try:
                with self.assertRaisesRegex(ValueError, "驗證失敗"):
                    pre.get(*args())
                with self.assertRaisesRegex(ValueError, "驗證失敗"):
                    pre.get(*args())
                self.assertEqual(len(calls), 2)
                self.assertEqual(pre._cache_bytes, 0)
            finally:
                pre.shutdown()

    def test_prefetch_bounded_queue_and_unblocked_visible_fetch(self):
        gate = threading.Event()
        entered = threading.Event()
        def fetcher(url, key, bucket, path, expected_sha):
            if "prefetch" in path:
                entered.set()
                gate.wait(2)
            return PNG
        pre = PrivateImagePrefetcher(fetcher=fetcher)
        try:
            for i in range(MAX_PENDING):
                params = list(args())
                params[3] = "packs/prefetch-" + str(i) + ".png"
                self.assertTrue(pre.prefetch(*params))
            self.assertTrue(entered.wait(2))
            params = list(args())
            params[3] = "packs/prefetch-over-limit.png"
            self.assertFalse(pre.prefetch(*params))
            # Foreground key not in the pending prefetch queue is fetched
            # synchronously: no wait for the saturated background workers.
            start = time.perf_counter()
            image, hit = pre.get(*args("foreground"))
            self.assertEqual(image, PNG)
            self.assertFalse(hit)
            self.assertLess(time.perf_counter() - start, 1.0)
        finally:
            gate.set()
            pre.shutdown()

    def test_lru_size_limit_and_ttl(self):
        pre = PrivateImagePrefetcher(fetcher=lambda *a: PNG)
        try:
            for i in range(MAX_IMAGES + 8):
                params = list(args())
                params[3] = f"packs/unique-{i}.png"
                pre.get(*params)
            self.assertLessEqual(len(pre._cache), MAX_IMAGES)
            self.assertLessEqual(pre._cache_bytes, MAX_CACHE_BYTES)
            self.assertGreaterEqual(pre._cache_bytes, 0)
            # Force expiration: removing entries must keep memory accounting.
            with pre._lock:
                for k, (_, img) in list(pre._cache.items()):
                    pre._cache[k] = (-99999, img)
                pre._trim_locked()
                self.assertEqual(pre._cache_bytes, 0)
        finally:
            pre.shutdown()

    def test_private_png_never_rendered_during_prefetch(self):
        # Guard accidental future edits: the worker module must not emit
        # browser-facing Streamlit elements, session state or public URLs.
        contents = (Path(__file__).resolve().parents[1] / "image_prefetch.py").read_text()
        self.assertNotIn("import streamlit", contents)
        self.assertNotIn("st.image(", contents)
        self.assertNotIn("st.session_state", contents)
        self.assertNotIn("create_signed_url", contents)


if __name__ == "__main__":
    unittest.main()
