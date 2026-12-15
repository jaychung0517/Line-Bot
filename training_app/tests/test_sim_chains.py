"""櫃買中心產業價值鏈對照表：解析、格式、抓取失敗時不覆寫。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim import chains  # noqa: E402

CO = '<td class="company"><a href="company_basic.php?stk_code={c}" class="company-text-over">x</a></td>'


def page(chain: str, blocks: list[tuple[str, str, list[str]]]) -> str:
    """模仿平台頁面：每個細項的公司清單出現兩次（隱藏版＋顯示版）。"""
    body = "".join(f'<div id="companyList_{i}" title="{t}" class="x-hidden"><table>{"".join(CO.format(c=c) for c in cs)}</table></div>'
                   for i, t, cs in blocks)
    return f'<html><span>產業價值鏈資訊平台 &gt; {chain}產業鏈簡介 </span>{body}{body}</html>'


class ParseTests(unittest.TestCase):
    def test_parse_chain_page_dedupes_and_keeps_order(self):
        html = page("電腦及週邊設備", [("FM00", "伺服器", ["6669", "2376", "6669"]),
                                    ("FJ00", "散熱片、風扇馬達、散熱模組", ["3017"])])
        name, segs = chains.parse_chain_page(html)
        self.assertEqual(name, "電腦及週邊設備")
        self.assertEqual(segs, [("伺服器", ["6669", "2376"]), ("散熱片、風扇馬達、散熱模組", ["3017"])])

    def test_chain_codes_from_index(self):
        idx = '<a href="introduce.php?ic=D000">半導體</a><a href="introduce.php?ic=F000">x</a><a href="introduce.php?ic=D000">'
        self.assertEqual(chains.chain_codes(idx), ["D000", "F000"])

    def test_format_chain_groups_by_chain(self):
        pairs = [["人工智慧", "運算設備"], ["電腦及週邊設備", "伺服器"], ["電腦及週邊設備", "散熱片、風扇馬達、散熱模組"]]
        self.assertEqual(chains.format_chain(pairs),
                         "人工智慧：運算設備；電腦及週邊設備：伺服器／散熱片、風扇馬達、散熱模組")
        self.assertEqual(chains.format_chain([]), "")


class CrawlTests(unittest.TestCase):
    def fake_fetch(self, n_chains: int):
        idx = "".join(f'<a href="introduce.php?ic=C{i:03d}">' for i in range(n_chains))

        def fetch(url: str) -> str:
            if "index.php" in url:
                return idx
            i = int(url.split("ic=C")[1])
            return page(f"鏈{i}", [(f"S{i}", f"細項{i}", [str(1000 + i), "2330"])])
        return fetch

    def test_crawl_maps_codes_to_pairs(self):
        got = chains.crawl(self.fake_fetch(3), sleep=0)
        self.assertEqual(got["2330"], [["鏈0", "細項0"], ["鏈1", "細項1"], ["鏈2", "細項2"]])
        self.assertEqual(got["1001"], [["鏈1", "細項1"]])

    def test_crawl_refuses_thin_result(self):
        out = Path(tempfile.mkdtemp()) / "ic_chain.json"
        rc = chains.main(["--out", str(out)], fetch=self.fake_fetch(2), sleep=0)
        self.assertEqual(rc, 1)
        self.assertFalse(out.exists())

    def test_main_refuses_when_chain_pages_fail(self):
        # 首頁列了 5 條，其中 2 條回錯誤頁（HTTP 200 但沒有細項）→ 代碼數夠也不覆寫
        out = Path(tempfile.mkdtemp()) / "ic_chain.json"
        ok = self.fake_fetch(5)
        fetch = lambda u: "<html>error</html>" if u.endswith(("ic=C003", "ic=C004")) else ok(u)
        old = (chains.MIN_CHAINS, chains.MIN_CODES)
        chains.MIN_CHAINS, chains.MIN_CODES = 3, 3
        try:
            self.assertEqual(chains.main(["--out", str(out)], fetch=fetch, sleep=0), 1)
        finally:
            chains.MIN_CHAINS, chains.MIN_CODES = old
        self.assertFalse(out.exists())

    def test_main_writes_when_enough(self):
        out = Path(tempfile.mkdtemp()) / "ic_chain.json"
        old = (chains.MIN_CHAINS, chains.MIN_CODES)
        chains.MIN_CHAINS, chains.MIN_CODES = 3, 3
        try:
            self.assertEqual(chains.main(["--out", str(out)], fetch=self.fake_fetch(3), sleep=0), 0)
        finally:
            chains.MIN_CHAINS, chains.MIN_CODES = old
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["source"], "https://ic.tpex.org.tw/")
        self.assertEqual(chains.load_chains(out)["1002"], "鏈2：細項2")


class LoadTests(unittest.TestCase):
    def test_load_chains_missing_or_bad_file_is_empty(self):
        d = Path(tempfile.mkdtemp())
        self.assertEqual(chains.load_chains(d / "nope.json"), {})
        (d / "bad.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(chains.load_chains(d / "bad.json"), {})


if __name__ == "__main__":
    unittest.main()
