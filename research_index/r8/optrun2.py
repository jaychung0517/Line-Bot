"""O1 月初買權的延伸：價差、固定預算、搭配較簡單的 ETF 規則，並和台指期（微台）月初加碼對照。"""
import sys
sys.argv = [sys.argv[0], sys.argv[1], *(sys.argv[2:] or ["1", "1", "/mnt/project-files/index-r8/data/txo"])]
from research_index.r8.optrun import *          # noqa  （共用資料與 mk）

inI = sig.i_expo(b, c > sig.ema(c, 200), sig.rvol(c))
bases = {"現行": E, "B＋底部": np.where(bot, 2., b * 1.), "只有B": b * 1.}
C = {}
for nb_, e in bases.items():
    C[nb_] = (e, r_none)
    for lab, sp in {"平價 1倍": [(1., "C", 1., 6)], "平價 2倍": [(1., "C", 2., 6)], "平價 3倍": [(1., "C", 3., 6)],
                    "價差100/103 2倍": [(1., "C", 2., 6), (1.03, "C", -2., 6)], "價差100/105 2倍": [(1., "C", 2., 6), (1.05, "C", -2., 6)],
                    "平價 預算1%": [(1., "C", (.01, 1), 6)], "平價 預算2%": [(1., "C", (.02, 1), 6)], "平價 預算3%": [(1., "C", (.03, 1), 6)],
                    "價外2% 預算1%": [(1.02, "C", (.01, 1), 6)]}.items():
        C[f"{nb_}＋月初 {lab}"] = (e, mk(hold_tom & b, sp))
C["現行＋月初 平價2倍（不管B）"] = (E, mk(hold_tom, [(1., "C", 2., 6)]))
C["現行＋月初 平價2倍（B 出場時也做，1倍）"] = (E, lambda t: (("a", [(1., "C", 2. if b[t] else 1., 6)], 0) if hold_tom[t] else (None, [], 0)))


def one_run2(k):
    e, r = C[k]
    return k, O.simulate(M, e, r, D.start)


if __name__ == "__main__":
    R0, _ = run8(D.Ron[:, :2], D.Rid[:, :2], D.rcash, etf_w(E), D.start, "open1")
    with Pool(4) as p:
        res = dict(p.map(one_run2, list(C), chunksize=2))
    # 台指期對照：同樣在 T 日 13:45 進出（期貨收盤晚於現貨），成本每邊 0.02%（微台手續費＋1 點滑價＋稅）
    rt = (1 + D.Ron[:, 4]) * (1 + D.Rid[:, 4]) - 1
    for nb_, e in bases.items():
        rb = res[nb_][0]
        for u in (.5, 1.):
            p = np.r_[0, (hold_tom & b)[:-1]] * u
            ov = p * rt - np.abs(np.diff(np.r_[0, p])) * 2e-4
            res[f"{nb_}＋月初 台指期{u}倍"] = (rb + ov[D.start:], np.zeros(len(rb)), dict(prem_py=0, cost_py=0))
    m = d >= "2006"; rows = []
    for k, (r, pr, st) in res.items():
        s = show(r, d); bp = boot_p(r[m], R0[m], n=2000)
        s.update(name=k, dlog=round(bp[0], 2), p=round(bp[3], 4), prem_py=round(st["prem_py"], 1), cost_py=round(st["cost_py"], 2),
                 pr_med=round(float(np.median(pr[(pr > 0) & m])) * 100, 1) if (pr > 0).any() else 0, pr_max=round(pr.max() * 100, 1))
        for a, q in (("2006", "2013"), ("2013", "2020"), ("2020", "2027")):
            s["d" + a[2:]] = round(show(r, d, None, a, q)["cagr"] - show(R0, d, None, a, q)["cagr"], 2)
        rows.append(s)
    T = pd.DataFrame(rows).set_index("name"); T.to_csv(out); pd.to_pickle({k: v[0] for k, v in res.items()}, out.replace(".csv", ".pkl"))
    pd.set_option("display.width", 260); print(T.to_string())
