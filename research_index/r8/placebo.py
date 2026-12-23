"""月初效果是不是碰巧：把同樣的 4 天平價買權（預算 1%）放到當月其他位置；以及逐年、移除最好幾段、入選門檻。"""
import sys
sys.argv = [sys.argv[0], "/dev/null", "1", "1", "/mnt/project-files/index-r8/data/txo"]
from research_index.r8.optrun import *       # noqa
ym = pd.Series(D.date).str[:7]
pos = ym.groupby(ym).cumcount().to_numpy()
rev = ym.groupby(ym).cumcount(ascending=False).to_numpy()
SPEC = [(1., "C", (.01, 1), 6)]


def windows():
    w = {}
    for k in range(0, 17):                       # 月初第 k+1 個交易日開始的 4 天
        w[f"第{k + 1}～{k + 4}日"] = (pos >= k) & (pos < k + 4)
    for last, first in ((0, 3), (1, 2), (1, 3), (1, 4), (2, 3), (2, 4), (3, 3), (0, 5), (1, 5), (4, 0)):
        w[f"月底{last}＋月初{first}"] = (rev < last) | (pos < first)
    return w


WW = windows()


def f(k):
    h = np.r_[WW[k][1:], False]
    r, pr, st = O.simulate(M, E, mk(h & b, SPEC), D.start)
    return k, r


if __name__ == "__main__":
    R0, _ = run8(D.Ron[:, :2], D.Rid[:, :2], D.rcash, etf_w(E), D.start, "open1")
    with Pool(4) as p:
        res = p.map(f, list(WW))
    m = d >= "2006"
    for k, r in res:
        s = show(r, d); bp = boot_p(r[m], R0[m], n=2000)
        px = [round(show(r, d, None, a, q)["cagr"] - show(R0, d, None, a, q)["cagr"], 2) for a, q in (("2002", "2006"), ("2006", "2013"), ("2013", "2020"), ("2020", "2027"))]
        print(f"{k:12s} 年化{s['cagr']:6.2f} 回落{s['mdd']:7.2f} PF{s['pf_m']:5.2f} 差{bp[0]:6.2f} p{bp[3]:.3f} 各段{px}")
