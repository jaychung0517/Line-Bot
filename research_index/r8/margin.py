"""把保證金現金算進去：P5 賣買權、微台月初加碼，和不用保證金的 P1／P2 比。"""
import sys
sys.argv = [sys.argv[0], "/dev/null", "1", "1", "/mnt/project-files/index-r8/data/txo"]
from research_index.r8.gates import *       # noqa
cond = (E > 0) & (E < 1.01)
rt = (1 + D.Ron[:, 4]) * (1 + D.Rid[:, 4]) - 1
if __name__ == "__main__":
    line("現行", R0)
    line("P5 不算保證金", O.simulate(M, E, mk(cond, [(1.05, "C", -1., 20)], 0), D.start)[0])
    for g in (.06, .10):
        line(f"P5 賣出期間留{g:.0%}現金", O.simulate(M, np.where(cond, 1 - g, E), mk(cond, [(1.05, "C", -1. + g, 20)], 0), D.start)[0])
    for u, res in ((.5, 0), (.5, .05), (.5, .10), (1., 0), (1., .10), (1., .20)):
        rb = O.simulate(M, E, r_none, D.start, reserve=res)[0]; p = np.r_[0, W0[:-1]] * u
        line(f"微台月初{u}倍 常留{res:.0%}現金", rb + (p * rt - np.abs(np.diff(np.r_[0, p])) * 2e-4)[D.start:])
    for u, lab in ((1., "1倍"), (2., "2倍")):
        r, pr, st = O.simulate(M, E, mk(W0, [(1., "C", u, 6)]), D.start); line(f"月初買權名目{lab}", r)
    s1 = O.simulate(M, E, mk(W0, [(1., "C", (.01, 1), 6)]), D.start)
    print("P1 月份虧光次數、連續虧損：")
    t = pd.read_csv("/home/user/r8/recheck_trades.csv"); w = (t.報酬 < 0).astype(int); print("最長連虧筆數", max(len(z) for z in "".join(w.astype(str)).split("0")), "虧 90% 以上", (t.報酬 < -.9).sum(), "全部", len(t))
    for bu in (.01, .02):
        print("P 選擇權腿年度貢獻", pd.Series(np.log1p(cand(E, bu)[m]) - np.log1p(R0[m])).groupby(pd.Series(d[m]).str[:4]).sum().mul(100).round(1).to_dict())
