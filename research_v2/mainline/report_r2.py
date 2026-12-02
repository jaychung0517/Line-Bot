"""主線 V2 第二輪：逐年滾動研究報告與條件卡（規格 2026-12-02-mainline-round2-swing-design §7）。

用法
  python -m research_v2.mainline.report_r2 --build R2_BUILD_DIR --study R2_STUDY_DIR --frozen COMMIT --out report.md
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from research_v2.mainline.exits import SWING_IDS
from research_v2.mainline.metrics import summarize
from research_v2.mainline.study_a import PATTERNS, _levels
from research_v2.mainline.study_r2 import COLS, ENTRIES, FACTORS_R2, MIN_N, YEARS, _mask, stack

MIN_OOS_N = 10          # 某年樣本外至少 10 筆才計入該年
CARD_MIN_FREQ = 4       # 入選次數門檻
CARD_MIN_POS = 0.7      # 樣本外年份平均為正的比例門檻

ENTRY_TXT = {"OPEN": "T+1 開盤價買進（開盤漲停放棄）",
             "LIMIT_TC": "以 T 日收盤價掛限價單：T+1 開盤 ≤ 該價則以開盤價成交；否則盤中回到該價才成交；沒回到就不買"}
EXIT_TXT = {"H20": "持有 20 個交易日，收盤賣出", "H30": "持有 30 個交易日，收盤賣出", "H40": "持有 40 個交易日，收盤賣出",
            "EMA20X": "收盤跌破 EMA20，隔天開盤賣出（最長 60 日）",
            "TRAIL10": "從進場後最高收盤回落 10%（收盤判斷），隔天開盤賣出（最長 60 日）",
            "TRAIL15": "從進場後最高收盤回落 15%（收盤判斷），隔天開盤賣出（最長 60 日）",
            "SL10_TP20": "停損 −10%、停利 +20%，都沒碰到則第 60 日收盤賣出",
            "SL10_TPNONE": "停損 −10%、不設停利，第 60 日收盤賣出",
            "SL10_TP30": "停損 −10%、停利 +30%，都沒碰到則第 60 日收盤賣出",
            "HALF20_EMA20": "停損 −10%；+20% 先賣一半，剩下一半收盤跌破 EMA20 隔天開盤賣出（最長 60 日）",
            "ATR_TRAIL": "停損 = 進場價 − 2×ATR14；收盤低於「最高收盤 − 3×ATR14」隔天開盤賣出（最長 60 日）"}
PLAIN = {"型態": {"low_base": "爆量前低檔整理（近 20 日振幅 ≤12%、位於 120 日區間下 35%、不高於 60 日均價 5%）",
                  "spring_reclaim": "前一日破底翻（跌破前 20 日低點後收回且收紅）",
                  "bullish_fvg": "前一日形成向上跳空缺口（FVG）", "prior_20d_breakout": "前一日收盤突破前 20 日高點",
                  "prior_52w_breakout": "前一日收盤突破前 252 日高點",
                  "breakout_momentum": "前一日收盤 > MA20 > MA60 且近 5 日漲 4%～12%",
                  "support_resistance_flip": "前兩日突破壓力、前一日回測不破（支撐壓力互換）",
                  "ath": "前一日收盤創資料內歷史新高", "pattern_none": "爆量前不符合任何既有型態"},
         "爆量倍率": "成交量為基準量的 {} 倍", "252日位階": "T 收盤位於一年（252 日）高低區間的 {}%",
         "EMA20乖離": "T 收盤相對 EMA20 乖離 {}%", "EMA20斜率": "EMA20 近 5 日變化 {}%",
         "大盤狀態": {"bull": "大盤多頭（T−1 加權指數 > EMA20 且 EMA20 上彎）",
                      "bear": "大盤空頭（T−1 加權指數 < EMA20 且 EMA20 下彎）", "range": "大盤盤整（非多頭也非空頭）"},
         "大盤乖離": "T−1 加權指數相對 EMA20 乖離 {}%",
         "熱度A": "產業成交值占比為自身 60 日中位數的 {} 倍（T−1）",
         "熱度B": "產業近 20 日相對大盤強弱位於全期五分位 {}（Q1 最弱、Q5 最強）",
         "熱度C": "同產業近 5 日爆量家數占比位於全期五分位 {}（Q1 最少、Q5 最多）",
         "跳空": "T+1 開盤相對 T 收盤 {}%", "大盤20日漲幅": "T−1 加權指數近 20 日漲幅 {}%",
         "K棒實體": "近 10 日平均 K 棒實體占收盤 {}%", "波動度": "ATR14 占收盤 {}%",
         "量能趨勢": "20 日均量 ÷ 60 日均量 {}", "5日漲幅": "近 5 日漲幅 {}%"}
REASON = {"252日位階": {"80-100": "接近一年高點，上方套牢賣壓少，爆量後較容易延續",
                        "0-20": "長期低檔爆量常是止跌訊號，但也可能只是反彈"},
          "EMA20乖離": {"<=-5": "短線跌深、遠離月線，爆量可能是跌深反彈的起點",
                        "5~10": "已站上月線但還不過熱", ">10": "離月線太遠，追高風險大"},
          "EMA20斜率": {">2": "月線明確上彎，中期趨勢向上", "<=-2": "月線下彎，屬逆勢反彈"},
          "大盤狀態": {"bull": "大盤順風，個股波段較容易走得出來", "bear": "大盤弱勢時逆勢爆量的股票，代表有獨立買盤"},
          "跳空": {"<=0": "隔天沒有被追價，短線賣壓先出來，買在比較低的位置",
                   ">5": "隔天大幅開高，買點已經墊高，回檔空間變大"},
          "熱度C": {"Q1": "同產業很少同時爆量，屬個股自身的動能，不是一窩蜂的題材"},
          "大盤20日漲幅": {">5": "大盤短期強勢", "<=-5": "大盤短期急跌後"},
          "K棒實體": {">4": "近期 K 棒波動很大，籌碼不穩", "<=1.5": "近期 K 棒小、整理沉澱"},
          "波動度": {">7": "高波動股，停損容易被觸發", "<=3": "低波動股，走勢較穩"},
          "量能趨勢": {">2": "近月量能已明顯放大", "<=0.8": "近月量縮，爆量是由靜轉動"},
          "5日漲幅": {">10": "爆量前已大漲，追高風險高", "<=0": "爆量前沒有先漲，屬剛起動"}}


def _f(x, d=2):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{d}f}"


def plain(part: str) -> str:
    name, lvl = part.split("=", 1)
    p = PLAIN.get(name)
    if isinstance(p, dict):
        return p.get(lvl, part)
    return p.format(lvl) if p else part


def reason(part: str) -> str:
    name, lvl = part.split("=", 1)
    return REASON.get(name, {}).get(lvl, "")


def _pass(df, col="mean_cons", d5="drop5_cons"):
    return (df[col] > 0) & (df[d5] > 0)


HOLD_DAYS = {"H20": 20, "H30": 30, "H40": 40}


def market_check(ev_dates: np.ndarray, v: np.ndarray, bench: pd.DataFrame, hold: int | None) -> dict:
    """與基準比較（固定持有出場才計算基準報酬；基準取 T 收盤到 T+hold 收盤）。
    回傳 mkt（基準平均 %）、excess（個股 − 基準平均）、beta、alpha（= 個股平均 − beta × 基準平均）、episodes。"""
    t = bench.sort_values("date").reset_index(drop=True)
    pos = {d: i for i, d in enumerate(t["date"])}
    c = t["close"].to_numpy(float)
    ok = np.isfinite(v)
    idx = np.array(sorted({pos[d] for d in ev_dates[ok] if d in pos}))
    episodes = 1 + int((np.diff(idx) > 20).sum()) if len(idx) else 0
    out = {"mkt": np.nan, "excess": np.nan, "beta": np.nan, "alpha": np.nan, "episodes": episodes}
    if hold is None:
        return out
    mr = np.array([(c[pos[d] + hold] / c[pos[d]] - 1) * 100 if d in pos and pos[d] + hold < len(c) else np.nan
                   for d in ev_dates])
    g = ok & np.isfinite(mr)
    if g.sum() < 3:
        return out
    x, y = mr[g], v[g]
    beta = float(np.cov(y, x)[0, 1] / np.var(x, ddof=1)) if np.var(x) > 0 else np.nan
    out.update(mkt=float(x.mean()), excess=float((y - x).mean()), beta=beta, alpha=float(y.mean() - beta * x.mean()))
    return out


def ew_index(adj: pd.DataFrame) -> pd.DataFrame:
    """等權、含息（還原價）的全市場普通股指數：每日各股報酬平均後累乘；|日報酬| > 10.5% 視為缺值。"""
    r = adj.groupby("code", sort=False)["a_close"].pct_change(fill_method=None)
    r = r.where(r.abs() <= 0.105)
    m = r.groupby(adj["date"]).mean().fillna(0.0).sort_index()
    return pd.DataFrame({"date": m.index, "close": 100 * np.cumprod(1 + m.to_numpy())})


def episode_table(ev_dates: np.ndarray, v: np.ndarray, cal: list) -> pd.DataFrame:
    """事件依交易日排序，相隔 > 20 個交易日視為新的一波；每波：起訖、筆數、平均、最差、勝率、任 5 日最多訊號數。"""
    pos = {d: i for i, d in enumerate(cal)}
    ok = np.isfinite(v) & np.array([d in pos for d in ev_dates])
    df = pd.DataFrame({"d": ev_dates[ok], "v": v[ok]})
    if not len(df):
        return pd.DataFrame(columns=["start", "end", "n", "mean", "worst", "win", "max5"])
    df["i"] = df["d"].map(pos)
    df = df.sort_values("i")
    df["ep"] = (df["i"].diff() > 20).cumsum()
    rows = []
    for _, g in df.groupby("ep"):
        ii = g["i"].to_numpy()
        max5 = max(int(((ii >= x) & (ii < x + 5)).sum()) for x in ii)
        rows.append({"start": g["d"].iloc[0], "end": g["d"].iloc[-1], "n": len(g), "mean": g["v"].mean(),
                     "worst": g["v"].min(), "win": (g["v"] > 0).mean(), "max5": max5})
    return pd.DataFrame(rows)


def report_r2(folds, oos, ctl, ev, nets, factors=FACTORS_R2, patterns=PATTERNS, frozen_commit="", taiex=None,
              ew=None) -> str:
    """taiex：加權價格指數（不含息）；ew：等權含息全市場指數（ew_index）。"""
    xm, xc = stack(nets, "main"), stack(nets, "cons")
    L = ["# 主線 V2 第二輪｜聚焦波段：逐年滾動選規則與條件卡", "",
         "> 逐筆淨報酬 %。主成本：手續費 0.1425%×2.8 折＋證交稅 0.3%；保守成本：手續費全額＋買賣各 1 檔滑價。"
         "**篩選一律用保守成本**。母體：流動性、乾淨、有效暖機 252 根、20 日內首次、T+60 有資料的爆量紅 K 事件。", "",
         "## 1. 方法與過程揭露", "",
         f"- 選規則的程式（因子、門檻、出場清單）於提交 `{frozen_commit}` 凍結後才執行，選規則的結果產出前沒有再改動。",
         "- **報告階段的設定是在看過滾動結果後才定的**：條件卡門檻（被選中 ≥4 次、樣本外有效年 ≥3、樣本外為正年份 ≥70%）、"
         "每年至少 10 筆、條件重疊 >70% 只留一條。條件卡因此是**依樣本外結果挑出**的，卡上的逐年樣本外數字會偏樂觀。",
         "- **新因子（大盤 20 日漲幅、K 棒實體、波動度等）來自方案 C 的特徵重要性**，而方案 C 已看過 2019–2026 每一年；"
         "分段界線也是研究者在知道這些結果後訂的。所以 2021–2026 對「大盤急跌後反彈」這個主題並不是完全乾淨的樣本外。",
         "- 熱度 B、C 的五分位界線沿用第一輪（以 2017–2026 全期計算），滾動時訓練期也用到後面年份的分布；只影響分段標籤。",
         "- 每個檢驗年 Y：只用 Y 第一個交易日往前 60 個交易日之前的事件挑規則（2～3 個條件 × 2 種進場 × 11 種波段出場），"
         f"入選需 n ≥ {MIN_N}、≥4 個年份各 ≥10 筆、刪前 5%（無條件進位）後 > 0、贏過以月為區塊的隨機基準 p99、"
         "正報酬年 ≥ 60%、最差年 ≥ −2%；再看入選規則在 Y 年的實際表現。",
         "- 2020 年的訓練資料只有 2017–2019 三年，達不到「≥4 個有效年份」，依設計沒有入選規則；實際樣本外年份為 2021–2026。",
         "- 2025–2026 在第一輪已看過（保留期與方案 C），第二輪對這兩年仍是逐年滾動的樣本外，但研究者已知道那兩年的大致市況。",
         "- 對照組：同一年、同一欄（進場×出場）中，訓練期沒有入選、但 n ≥ 100 的組合，每欄抽 150 個。", ""]
    # 2. 逐年
    L += ["## 2. 逐年樣本外總表", "",
          f"樣本外通過 = 該年 ≥ {MIN_OOS_N} 筆、保守成本平均 > 0 且刪前 5% 後 > 0。對照組依入選組的欄位組成加權。"
          "注意：同一年的入選規則高度重疊（同一批事件、同一個大盤急跌主題，只差進出場），實際證據約等於每年一個結果；"
          "對照組沒有偏向大盤急跌，所以這張表比較的是「有沒有抓大盤急跌的時機」，不能直接解讀為選股能力。", "",
          "| 檢驗年 | 訓練事件 | 候選 | 入選 | 入選（該年 ≥10 筆） | 入選通過率 | 入選平均（中位數）% | 對照組通過率（同欄位組成） |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for _, f in folds.iterrows():
        o = oos[(oos["year"] == f.year) & (oos["n"] >= MIN_OOS_N)] if len(oos) else oos
        c = ctl[(ctl["year"] == f.year) & (ctl["n"] >= MIN_OOS_N)] if len(ctl) else ctl
        if len(o):
            pr = _pass(o).mean()
            w = o["col"].value_counts(normalize=True)
            cr = c.assign(p=_pass(c)).groupby("col")["p"].mean() if len(c) else pd.Series(dtype=float)
            j = w.index.intersection(cr.index)
            cadj = float((w[j] * cr[j]).sum() / w[j].sum()) if len(j) else np.nan
            L.append(f"| {f.year} | {f.train_events:,} | {f.n_candidates:,} | {f.n_selected:,} | {len(o):,} | {pr:.1%} | "
                     f"{_f(o['mean_cons'].median())} | {_f(cadj * 100, 1)}% |")
        else:
            L.append(f"| {f.year} | {f.train_events:,} | {f.n_candidates:,} | {f.n_selected:,} | 0 | — | — | — |")
    benches = [(n, b) for n, b in (("加權價格指數（不含息）", taiex), ("等權含息全市場", ew)) if b is not None]
    if benches:
        L += ["", "### 大盤調整基準（全期，保守成本，持有 20／30 日）", "",
              "個股報酬含息（還原價）且已扣成本；加權價格指數不含息、也不扣成本，所以對加權指數的超額會略偏高、"
              "對等權含息指數較公平。beta／alpha 為逐筆報酬對同期基準報酬的迴歸。", "",
              "| 母體 | 進場／出場 | 基準 | 筆數 | 平均 % | 同期基準 % | 超額 % | beta | alpha % |",
              "|---|---|---|---:|---:|---:|---:|---:|---:|"]
        groups = {"全部事件": np.ones(len(ev), bool)}
        if "mkt_ret20_tm1_b" in ev:
            groups["只用「大盤近 20 日跌 ≥5%」"] = (ev["mkt_ret20_tm1_b"] == "<=-5").to_numpy()
        for gname, gm in groups.items():
            for col in ("OPEN|H20", "LIMIT_TC|H30"):
                k = COLS.index(col)
                v = xc[gm, k]
                for bn, b in benches:
                    r = market_check(ev.loc[gm, "date"].to_numpy(), v, b, HOLD_DAYS[col.split("|")[1]])
                    L.append(f"| {gname} | {col.replace('|', '／')} | {bn} | {int(np.isfinite(v).sum()):,} | "
                             f"{_f(np.nanmean(v))} | {_f(r['mkt'])} | {_f(r['excess'])} | {_f(r['beta'])} | {_f(r['alpha'])} |")
    # 3. 出場
    L += ["", "## 3. 出場方式比較（滾動樣本外）", "",
          "「全部事件」為同年所有事件不加條件的保守成本平均（基準）；「入選規則」為該欄被選中的規則在當年的表現。", "",
          "| 進場 | 出場 | 全部事件 2021–26 平均 % | 入選規則數（年×規則） | 入選通過率 | 入選平均中位數 % |",
          "|---|---|---:|---:|---:|---:|"]
    ymask = ev["year"].astype(str).between("2021", "2026").to_numpy()
    for k, col in enumerate(COLS):
        e, x = col.split("|")
        base = np.nanmean(xc[ymask, k])
        o = oos[(oos["col"] == col) & (oos["n"] >= MIN_OOS_N)] if len(oos) else oos
        L.append(f"| {e} | {x} | {_f(base)} | {len(o):,} | {(_pass(o).mean() if len(o) else np.nan) * 100:.1f}% | "
                 f"{_f(o['mean_cons'].median()) if len(o) else '—'} |")
    # 4. 進場
    L += ["", "## 4. 進場方式比較：T+1 開盤 vs T 收盤限價", ""]
    nO, nL = int(np.isfinite(nets[("OPEN", "cons")][:, 0]).sum()), int(np.isfinite(nets[("LIMIT_TC", "cons")][:, 0]).sum())
    L += [f"- 成交事件數：開盤 {nO:,}；收盤限價 {nL:,}（{nL / max(nO, 1):.0%}）。", "",
          "全期（2017–2026，描述性、非樣本外）保守成本：", "",
          "| 出場 | 開盤 平均 | 開盤 刪5% | 限價 平均 | 限價 刪5% | 只有開盤買得到的事件 平均 |", "|---|---:|---:|---:|---:|---:|"]
    for k, x in enumerate(SWING_IDS):
        a, b = nets[("OPEN", "cons")][:, k], nets[("LIMIT_TC", "cons")][:, k]
        only = a[np.isfinite(a) & ~np.isfinite(b)]
        d5 = lambda v: summarize(pd.DataFrame({"net_pct": v[np.isfinite(v)], "date": "2020-01-01", "year": "2020",
                                               "code": "x", "days": 0}))["mean_drop_top5"]
        L.append(f"| {x} | {_f(np.nanmean(a))} | {_f(d5(a))} | {_f(np.nanmean(b))} | {_f(d5(b))} | {_f(only.mean() if len(only) else np.nan)} |")
    a, b = nets[("OPEN", "cons")], nets[("LIMIT_TC", "cons")]
    both = np.isfinite(a[:, 0]) & np.isfinite(b[:, 0])
    L += ["", f"兩種都成交的 {int(both.sum()):,} 個事件上比較（同一批事件）：", "",
          "| 出場 | 開盤 平均 | 限價 平均 |", "|---|---:|---:|"]
    for k, x in enumerate(SWING_IDS):
        L.append(f"| {x} | {_f(np.nanmean(a[both, k]))} | {_f(np.nanmean(b[both, k]))} |")
    L += ["", "「只有開盤買得到的事件」是隔天開高、而且整天沒回到前收的股票；這要到 T+1 收盤才知道，"
          "不能當成進場前的條件。實際可操作的問法是「依隔天開盤跳空幅度分組，開盤就買」：", ""]
    if "gap_t1_b" in ev:
        L += ["| 隔天開盤跳空 | 筆數 | H20 平均 | H30 平均 | H40 平均 |", "|---|---:|---:|---:|---:|"]
        for lvl in ["<=0", "0~1", "1~3", "3~5", ">5"]:
            m = (ev["gap_t1_b"] == lvl).to_numpy()
            L.append(f"| {lvl}% | {int(np.isfinite(a[m, 0]).sum()):,} | " + " | ".join(
                _f(np.nanmean(a[m, SWING_IDS.index(x)])) for x in ("H20", "H30", "H40")) + " |")
    # 5. 新因子
    L += ["", "## 5. 新因子單獨效果（全期描述性，非樣本外）", "",
          "開盤進場、保守成本，各分段的平均淨報酬 %（括號內為筆數）。", ""]
    show = ["H40", "TRAIL15", "SL10_TPNONE", "SL10_TP20"]
    idx = [COLS.index(f"OPEN|{x}") for x in show]
    L += ["| 因子=分段 | " + " | ".join(show) + " |", "|---|" + "---:|" * len(show)]
    for name in ("大盤20日漲幅", "K棒實體", "波動度", "量能趨勢", "5日漲幅"):
        col = factors.get(name)
        if not col or col not in ev:
            continue
        for lvl in sorted(ev[col].astype(str).unique()):
            if lvl == "NA":
                continue
            m = (ev[col] == lvl).to_numpy()
            L.append(f"| {name}={lvl}（{int(m.sum()):,}） | " + " | ".join(_f(np.nanmean(xc[m, k])) for k in idx) + " |")
    # 6. 入選頻率
    L += ["", "## 6. 入選頻率排行", ""]
    if len(oos):
        freq = oos.groupby("rule")["year"].nunique().rename("freq")
        oo = oos[oos["n"] >= MIN_OOS_N]
        pos = oo.groupby("rule").apply(lambda g: (g["mean_cons"] > 0).mean(), include_groups=False).rename("pos")
        yrs = oo.groupby("rule")["year"].nunique().rename("oos_years")
        tab = pd.concat([freq, pos, yrs], axis=1).fillna({"pos": np.nan, "oos_years": 0})
        top = tab[tab["freq"] >= CARD_MIN_FREQ].sort_values(["freq", "pos"], ascending=False)
        crash = int(top.index.str.contains("大盤20日漲幅=<=-5", regex=False).sum())
        L += [f"被選中 ≥ {CARD_MIN_FREQ} 次的規則共 {len(top):,} 條（總共 {len(tab):,} 條曾被選中），"
              f"其中 {crash:,} 條（{crash / max(len(top), 1):.0%}）包含「大盤近 20 日跌 ≥5%」。前 40 條：", "",
              "| 規則（條件／進場／出場） | 被選中次數 | 樣本外有效年數 | 樣本外平均為正的年份比例 | 各年樣本外平均 %（保守） |",
              "|---|---:|---:|---:|---|"]
        for rule, r in top.head(40).iterrows():
            g = oo[oo["rule"] == rule].sort_values("year")
            ys = "、".join(f"{int(y)}:{_f(v, 1)}" for y, v in zip(g["year"], g["mean_cons"]))
            L.append(f"| {rule.replace('|', '／')} | {int(r.freq)} | {int(r.oos_years)} | {_f(r.pos * 100, 0)}% | {ys} |")
        cards = top[(top["oos_years"] >= 3) & (top["pos"] >= CARD_MIN_POS)]
    else:
        L.append("沒有任何規則入選。")
        cards = pd.DataFrame()
    # 7. 條件卡
    L += ["", "## 7. 條件卡", "",
          f"入選標準：被選中 ≥ {CARD_MIN_FREQ} 次、樣本外有效年數 ≥ 3、樣本外平均為正的年份 ≥ {CARD_MIN_POS:.0%}。"
          "條件重疊度高的規則只保留被選中次數最多者。卡上全期數字含訓練期，僅供理解規模；判斷依據是第 6 節的逐年樣本外。", ""]
    F = {name: dict(lv) for name, lv in _levels(ev, factors, patterns)}
    used = []
    n_card = 0
    for rule, r in cards.iterrows():
        combo, entry, exit_id = [s.strip() for s in rule.split("|")]
        m = _mask(ev, combo, F)
        if any((m & u).sum() > 0.7 * min(m.sum(), u.sum()) for u in used):
            continue
        used.append(m)
        n_card += 1
        k = COLS.index(f"{entry}|{exit_id}")
        parts = combo.split(" & ")
        L += [f"### 卡 {n_card}", "", "**條件**", "",
              "- 共同前提：T 日爆量紅 K（量 ≥ 前 1 日、前 5 日均或前 60 日均任一的 2 倍，收盤 > 開盤），前 5 日均量 ≥ 1,000 張。"]
        L += [f"- {plain(p)}" for p in parts]
        L += [f"- 進場：{ENTRY_TXT[entry]}", f"- 出場：{EXIT_TXT[exit_id]}", "", "**背後的道理**", ""]
        rs = [reason(p) for p in parts if reason(p)]
        L += [f"- {t}" for t in rs] or ["- （此組合的道理待人工補充）"]
        L += ["", "**數字**", "", "| 成本 | 筆數 | 平均 | 中位數 | 勝率 | 刪前5%後 | 最大單筆虧損 | 最差月份平均 | 正報酬年比例 | 最差年 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for cost, x in (("主成本", xm), ("保守成本", xc)):
            v = x[m, k]
            sub = ev.loc[m, ["date", "year", "code"]].assign(net_pct=v, days=0)[np.isfinite(v)]
            s = summarize(sub)
            wm = sub.groupby(sub["date"].str[:7])["net_pct"].mean().min() if len(sub) else np.nan
            L.append(f"| {cost} | {s['n']:,} | {_f(s['mean'])} | {_f(s['median'])} | {s['win_rate']:.0%} | "
                     f"{_f(s['mean_drop_top5'])} | {_f(sub['net_pct'].min())} | {_f(wm)} | {_f(s['pos_year_ratio'])} | "
                     f"{_f(s['worst_year_mean'])} |")
        hold = HOLD_DAYS.get(exit_id)
        for bn, bdf in benches:
            r = market_check(ev.loc[m, "date"].to_numpy(), xc[m, k], bdf, hold)
            L += ["", f"對{bn}（保守成本）：同期 {_f(r['mkt'])}%、超額 {_f(r['excess'])}%、beta {_f(r['beta'])}、"
                      f"alpha {_f(r['alpha'])}%" + ("" if hold else "（非固定天數出場，未計算）")]
        if benches:
            cal = list(benches[0][1].sort_values("date")["date"])
            ep = episode_table(ev.loc[m, "date"].to_numpy(), xc[m, k], cal)
            lose = int((ep["mean"] < 0).sum())
            L += ["", f"**波段明細**（事件交易日相隔 > 20 個交易日算新的一波；共 {len(ep)} 波，其中 {lose} 波平均虧損）：", "",
                  "| 起 | 訖 | 筆數 | 平均 % | 最差單筆 % | 勝率 | 任 5 日最多訊號 |", "|---|---|---:|---:|---:|---:|---:|"]
            for _, e_ in ep.iterrows():
                L.append(f"| {e_.start} | {e_.end} | {int(e_.n)} | {_f(e_['mean'])} | {_f(e_.worst)} | {e_.win:.0%} | {int(e_.max5)} |")
        g = oos[(oos["rule"] == rule) & (oos["n"] >= MIN_OOS_N)].sort_values("year")
        L += ["", "逐年樣本外（保守成本）：" + "、".join(f"{int(y)} {_f(v, 1)}%（{int(n)} 筆）"
                                              for y, v, n in zip(g["year"], g["mean_cons"], g["n"])), ""]
        by_regime = ev.loc[m, "mkt_regime_tm1"] if "mkt_regime_tm1" in ev else None
        if by_regime is not None:
            rg = pd.Series(xc[m, k], index=by_regime.index).groupby(by_regime).agg(["count", "mean"])
            L.append("適用情境（依 T−1 大盤狀態，保守成本平均）：" + "、".join(
                f"{i} {_f(rr['mean'])}%（{int(rr['count'])} 筆）" for i, rr in rg.iterrows()))
            L.append("")
    if n_card == 0:
        L.append("沒有規則同時達到條件卡標準。")
    L += ["", "## 8. 已知限制", "",
          "- 只驗證盤後確認、隔日進場；限價成交假設在盤中觸價即成交，未考慮排隊。",
          "- 存活者偏誤（約 46 檔下市股無行情）；T+60 前下市或資料結束的事件不列入。",
          "- 「乾淨事件」篩選會看 T+1～T+40 是否有停牌等問題，T+41～T+60 的資料問題日以順延處理。",
          "- 條件卡全期數字含訓練期；組合之間重疊，入選數量不代表獨立策略數。",
          "- 保守成本對限價成交也加了買進滑價（限價單不會高於限價成交），對限價買法略為不利。",
          "- ATR 移動停利的盤中停損不會上移，只在收盤判斷移動停利線。",
          "- 資料到 T+60 前若長期停牌、只剩空白列，會以停牌前收盤出場（偏樂觀，罕見）；T+60 內下市者不列入（偏樂觀）。",
          "- 最終確認需靠 2026-11-14 之後的影子掃描。", ""]
    return "\n".join(L)


def main():
    from research_v2.mainline.study_r2 import load
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--study", required=True)
    ap.add_argument("--frozen", default="")
    ap.add_argument("--data", default="", help="V2 artifact 目錄（讀加權指數，計算同期大盤與超額）")
    ap.add_argument("--factors", default="research_v2/data/adj_factors.parquet")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ev, nets = load(Path(a.build))
    st = Path(a.study)
    from research_v2.mainline.events import load_panel, load_taiex
    from research_v2.mainline.features import pit_adjusted
    taiex = ew = None
    if a.data:
        taiex = load_taiex(Path(a.data))
        panel, _ = load_panel(Path(a.data), Path(a.factors))
        ew = ew_index(pit_adjusted(panel))
    txt = report_r2(pd.read_parquet(st / "r2_folds.parquet"), pd.read_parquet(st / "r2_oos.parquet"),
                    pd.read_parquet(st / "r2_control.parquet"), ev, nets, frozen_commit=a.frozen, taiex=taiex, ew=ew)
    Path(a.out).write_text(txt)
    print(txt[:3000])


if __name__ == "__main__":
    main()
