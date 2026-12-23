"""主要候選的 G4～G8 檢查（真實選擇權價格）。"""
import sys
sys.argv = [sys.argv[0], "/dev/null", "1", "1", "/mnt/project-files/index-r8/data/txo"]
from research_index.r8.placebo import *       # noqa
from research_index.r7.core import walk_forward
R0, _ = run8(D.Ron[:, :2], D.Rid[:, :2], D.rcash, etf_w(E), D.start, "open1")
m = d >= "2006"
Es = np.where(bot, 2., b * 1.)
W0 = hold_tom & b


def cand(e, bu, res=0., MM=M, m0=1.0, hold=W0):
    return O.simulate(MM, e, mk(hold, [(m0, "C", (bu, 1), 6)]), D.start, reserve=res)[0]


def line(nm, r, r0=R0):
    s, s0 = show(r, d), show(r0, d)
    bp = boot_p(r[m], r0[m], n=5000)
    seg = [round(show(r, d, None, a, q)["cagr"] - show(r0, d, None, a, q)["cagr"], 2) for a, q in (("2006", "2013"), ("2013", "2020"), ("2020", "2027"))]
    x = pd.Series(np.log1p(r[m]) - np.log1p(r0[m]))
    # 每個月初視窗是一段
    h = np.r_[False, W0[D.start:-1]][m] | np.r_[False, False, W0[D.start:-2]][m]
    g = x.groupby((h != np.r_[False, h[:-1]]).cumsum()).sum()
    y = len(x) / 252
    c3 = (np.exp((np.log1p(r[m]).sum() - g.nlargest(3).sum()) / y) - 1) * 100
    c10 = (np.exp((np.log1p(r[m]).sum() - g.nlargest(10).sum()) / y) - 1) * 100
    print(f"{nm:26s} 年化{s['cagr']:6.2f} 回落{s['mdd']:7.2f} PF{s['pf_m']:5.2f} 最差年{s['worst_y']:7.2f} 夏普{s['sharpe']:.2f}｜差90%({bp[1]:.2f}~{bp[2]:.2f}) p{bp[3]:.4f}｜各段{seg}｜去最好3段{c3:.2f} 去10段{c10:.2f}")


if __name__ == "__main__":
    line("現行", R0)
    M2 = O.Market(D, O.futures_frame(os.environ["IDX_RAW"]), 1., spread=2., real=real)
    M0 = O.Market(D, O.futures_frame(os.environ["IDX_RAW"]), 1., spread=0.5, real=real)
    for nb_, e in (("現行", E), ("B＋底部", Es)):
        for bu in (.01, .02):
            line(f"{nb_}＋買權{bu:.0%}", cand(e, bu))
            line(f"  常備現金{bu * 1.5:.1%}", cand(e, bu, bu * 1.5))
            line("  價差×2", cand(e, bu, 0, M2))
            line("  價差×0.5", cand(e, bu, 0, M0))
    # G6 ETF 滑價 0.2%（兩邊同時）
    O.BUY, O.SELL
    b_, s_ = O.BUY.copy(), O.SELL.copy()
    O.BUY[:] = b_ + .002; O.SELL[:] = s_ + .002
    r0s = O.simulate(M, E, r_none, D.start)[0]
    line("現行 滑價0.2%", r0s)
    for nb_, e in (("現行", E), ("B＋底部", Es)):
        line(f"{nb_}＋買權1% 滑價0.2%＋價差×2", cand(e, .01, 0, M2), r0s)
        line(f"{nb_}＋買權2% 滑價0.2%＋價差×2", cand(e, .02, 0, M2), r0s)
    O.BUY[:] = b_; O.SELL[:] = s_
    # G5a 視窗每年用過去資料挑（27 種位置）
    with Pool(4) as p:
        res = p.map(f, list(WW))
    R = np.column_stack([r for _, r in res]); names = [k for k, _ in res]
    # 用「相對現行的對數超額」平均最高者
    X = np.log1p(R) - np.log1p(R0)[:, None]; yr = pd.Series(d).str[:4].astype(int).to_numpy(); o = R0.copy(); pick = []
    for y in range(2006, 2027):
        k = int(X[(yr < y) & (yr >= 2002)].mean(0).argmax()); o[yr == y] = R[yr == y, k]; pick.append(names[k])
    line("G5 視窗逐年挑", o); print(pick)
