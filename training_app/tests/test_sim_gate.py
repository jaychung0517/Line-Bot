"""模擬下單：失敗後暫停重抓（FailGate）、短時間記住讀取結果（Memo）。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.gate import FailGate, Memo


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class GateTests(unittest.TestCase):
    def test_failure_pauses_retries_then_allows_again(self):
        clock, calls = Clock(), []
        gate = FailGate(ttl=300, clock=clock)

        def fail():
            calls.append(1)
            raise LookupError("down")
        self.assertEqual(gate.call("changes", fail, {}), {})
        self.assertEqual(gate.call("changes", fail, {}), {})
        self.assertEqual(len(calls), 1)
        self.assertEqual(gate.call("names", lambda: {"2330": "台積電"}, {}), {"2330": "台積電"})
        clock.t += 301
        self.assertEqual(gate.call("changes", lambda: {"1519": 2.1}, {}), {"1519": 2.1})

    def test_other_exceptions_propagate(self):
        gate = FailGate(ttl=300, clock=Clock())
        with self.assertRaises(ValueError):
            gate.call("x", lambda: (_ for _ in ()).throw(ValueError("bug")), None)

    def test_memo_reuses_until_ttl_or_invalidate(self):
        clock, reads = Clock(), []
        memo = Memo(ttl=20, clock=clock)

        def read():
            reads.append(1)
            return len(reads)
        self.assertEqual(memo.get("k", read), 1)
        self.assertEqual(memo.get("k", read), 1)
        clock.t += 21
        self.assertEqual(memo.get("k", read), 2)
        memo.invalidate()
        self.assertEqual(memo.get("k", read), 3)
        self.assertEqual(memo.get("other", read), 4)
        self.assertEqual(memo.get("other", read, force=True), 5)


if __name__ == "__main__":
    unittest.main()
