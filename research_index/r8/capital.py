"""資金與口數：以現在的指數水準（38,667 點，一口名目 193.3 萬）換算，總資金 X 萬做 n 口 ＝ 名目 n×193.3/X 倍。
另做整數口數限制：每次權利金不得超過總資金的 cap，超過就不做。"""
import sys
sys.argv = [sys.argv[0], "/dev/null", "1", "1", "/mnt/project-files/index-r8/data/txo"]
from research_index.r8.gates import *       # noqa
from research_index.r8.eng8 import stats
NOW = 38667 * 50 / 1e4


def mult_run(u, m=1.0, MM=M):
    return O.simulate(MM, E, mk(W0, [(m, "C", u, 6)]), D.start)


def job(a):
    cap, m = a
    r, pr, st = mult_run(NOW / cap, m)
    return cap, m, r, pr, st


if __name__ == "__main__":
    line("現行", R0)
    with Pool(4) as p:
        J = p.map(job, [(c_, m_) for m_ in (1.0, 1.03) for c_ in (50, 100, 200, 300, 500)])
    for cap, mm, r, pr, st in J:
        s = show(r, d); k = d >= "2006"; x = pd.Series(np.diff(np.r_[0, pr]) > .001)
        print(f"總資金{cap}萬 1口 K{mm:.0%} 名目{NOW / cap:.2f}倍 年化{s['cagr']} 回落{s['mdd']} PF{s['pf_m']} 最差年{s['worst_y']} 每年權利金{st['prem_py']:.1f}% 進場占比中位{np.median(pr[(pr > 0)]) * 100:.1f}%")
    t = pd.read_csv("/home/user/r8/tomtrades.csv"); t["y"] = t.buy.str[:4]
    print("權利金占指數% 分位", t.pct.quantile([.1, .5, .9, 1]).round(2).to_dict(), "2026", t[t.y == "2026"].pct.describe().round(2).to_dict())
    print("換成一口金額（以現在指數）元", (t.pct.quantile([.1, .5, .9, 1]) / 100 * 38667 * 50).round(-2).to_dict(), (t[t.y == "2026"].pct.median() / 100 * 38667 * 50).round(-2))
    big = {"2008-01-22": 0, "2015-08-24": 0, "2020-03-19": 0, "2024-08-05": 0, "2025-04-07": 0, "2026-11-16": 0, "2026-11-20": 0}
    print({k: round((D.c[np.flatnonzero(D.date == k)[0]] / D.c[np.flatnonzero(D.date == k)[0] - 1] - 1) * 100, 2) for k in big if k in D.date})
