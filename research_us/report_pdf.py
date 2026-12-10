"""美股大盤研究總報告（直式 A4 PDF）：研究初衷、六輪過程、結論、建議規則與限制。

文字內容取自 research_us/reports/us_r1..us_r6 的總結；圖表用第六輪設定重新計算
（各半、底部門檻 ≥20%、Nasdaq 2000 起套 S&P 當年參數）。
用法：python -m research_us.report_pdf --raw RAW_DIR --out research_us/reports/美股大盤研究總報告_20261210.pdf
      [--cache curves.pkl]（有快取就不重算）
"""
import argparse
import pickle
from pathlib import Path
from xml.sax.saxutils import escape

FONT_PATH = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"
FONT = "WQY"
GRAY, BLUE, ORANGE = "#8a8a8a", "#257de0", "#f47230"
INK, INK2, RULE, HEAD_BG, EMPH = "#1f1f1f", "#5c5c5c", "#d9d9d9", "#eef3fa", "#0f4a96"


def chart_data(raw_dir: Path) -> dict:
    from research_us.evaluate import START, half_half, hold, prepare
    from research_us.fetch import load_raw
    from research_us.instruments import calibrate
    from research_us.series import build
    from research_us.study2 import _since
    from research_us.study5 import compute
    from research_us.study6 import DD_MIN20
    raw = load_raw(raw_dir)
    h = {k: hold(prepare(raw, k, calibrate(build(raw, k))), "1x", START[k]) for k in ("SPX", "NDX")}
    r = compute(raw, DD_MIN20)
    out = {"hold": half_half(_since(h["SPX"], "2000"), _since(h["NDX"], "2000")),
           "last": str(raw["SPY"]["date"].iloc[-1])[:10]}
    for lv in (0.25, 0.5):
        out[lv] = half_half(_since(r["lv"][lv]["spx"], "2000"), r["lv"][lv]["ndx_cross"])
        out[("picks", lv)] = r["lv"][lv]["picks"]
    return out


def make_charts(d: dict, out_dir: Path) -> tuple[Path, Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    font_manager.fontManager.addfont(FONT_PATH)
    plt.rcParams.update({"font.family": "WenQuanYi Zen Hei", "axes.unicode_minus": False, "font.size": 9,
                         "axes.edgecolor": RULE, "axes.labelcolor": INK2, "xtick.color": INK2,
                         "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False})
    series = [("長抱 1 倍", d["hold"], GRAY), ("建議版：修正期 0.25 倍", d[0.25], BLUE),
              ("積極版：修正期 0.5 倍", d[0.5], ORANGE)]
    import pandas as pd
    paths = []
    for kind in ("equity", "dd"):
        fig, ax = plt.subplots(figsize=(6.8, 3.1), dpi=200)
        for name, c, col in series:
            x = pd.to_datetime(c["date"])
            eq = c["equity"] / c["equity"].iloc[0]
            y = eq if kind == "equity" else (eq / eq.cummax() - 1) * 100
            ax.plot(x, y, color=col, lw=1.4 if col != GRAY else 1.2, label=name)
            if kind == "equity":
                ax.annotate(f"{y.iloc[-1]:.1f} 倍", (x.iloc[-1], y.iloc[-1]), xytext=(4, 0),
                            textcoords="offset points", va="center", fontsize=8, color=INK)
        if kind == "equity":
            ax.set_yscale("log")
            ax.set_yticks([0.5, 1, 2, 4, 8, 16])
            ax.set_yticklabels(["0.5", "1", "2", "4", "8", "16"])
            ax.set_ylabel("資產（2000 年初 = 1，對數刻度）")
        else:
            ax.set_ylabel("距前高回落 %")
        ax.grid(axis="y", color="#ececec", lw=0.6)
        ax.legend(frameon=False, fontsize=8, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3,
                  borderaxespad=0.2)
        ax.margins(x=0.01)
        fig.tight_layout()
        p = out_dir / f"_chart_{kind}.png"
        fig.savefig(p)
        plt.close(fig)
        paths.append(p)
    return paths[0], paths[1]


# ---------------------------------------------------------------- PDF


def build_pdf(d: dict, out: Path):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    pdfmetrics.registerFont(TTFont(FONT, FONT_PATH, subfontIndex=0))
    PS = ParagraphStyle

    def ParagraphStyle(*a, **k):  # noqa: N802 — 中文斷行
        return PS(*a, wordWrap="CJK", **k)

    st = {
        "title": ParagraphStyle("t", fontName=FONT, fontSize=22, leading=30, textColor=INK, alignment=TA_CENTER),
        "sub": ParagraphStyle("s", fontName=FONT, fontSize=12, leading=18, textColor=INK2, alignment=TA_CENTER),
        "h1": ParagraphStyle("h1", fontName=FONT, fontSize=15, leading=22, textColor=INK, spaceBefore=6,
                             spaceAfter=8),
        "h2": ParagraphStyle("h2", fontName=FONT, fontSize=11.5, leading=17, textColor=INK, spaceBefore=8,
                             spaceAfter=4),
        "p": ParagraphStyle("p", fontName=FONT, fontSize=9.6, leading=15.5, textColor=INK, spaceAfter=5),
        "li": ParagraphStyle("li", fontName=FONT, fontSize=9.6, leading=15.5, textColor=INK, leftIndent=12,
                             bulletIndent=2, spaceAfter=3),
        "note": ParagraphStyle("n", fontName=FONT, fontSize=8.4, leading=12.5, textColor=INK2, spaceAfter=4),
        "cell": ParagraphStyle("c", fontName=FONT, fontSize=8.6, leading=12, textColor=INK),
        "cellr": ParagraphStyle("cr", fontName=FONT, fontSize=8.6, leading=12, textColor=INK, alignment=2),
        "box": ParagraphStyle("b", fontName=FONT, fontSize=10, leading=16, textColor=INK, spaceAfter=3),
    }
    W = A4[0] - 36 * mm
    S = []
    _P = Paragraph

    def Paragraph(t, style, **k):  # noqa: N802 — 字型沒有「−」與粗體：改用「-」與深藍色強調
        t = t.replace("−", "-").replace("<b>", f'<font color="{EMPH}">').replace("</b>", "</font>")
        return _P(t, style, **k)

    def h1(t):
        S.append(Paragraph(escape(t), st["h1"]))

    def h2(t):
        S.append(Paragraph(escape(t), st["h2"]))

    def p(t, style="p"):
        S.append(Paragraph(t, st[style]))

    def bullets(items):
        for t in items:
            S.append(Paragraph(t, st["li"], bulletText="•"))

    def note(t):
        S.append(Paragraph(t, st["note"]))

    def table(rows, widths=None, num_from=1, bold_rows=(), pad=3):
        data = []
        for i, r in enumerate(rows):
            line = []
            for j, c in enumerate(r):
                txt = escape(str(c))
                if i == 0 or i in bold_rows:
                    txt = f"<b>{txt}</b>"
                line.append(Paragraph(txt, st["cellr"] if j >= num_from else st["cell"]))
            data.append(line)
        if widths is None:
            first = W * 0.34 if len(rows[0]) > 2 else W * 0.5
            widths = [first] + [(W - first) / (len(rows[0]) - 1)] * (len(rows[0]) - 1)
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(HEAD_BG)),
                 ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(RULE)),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad)]
        for i in bold_rows:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff6e8")))
        t.setStyle(TableStyle(style))
        S.append(t)
        S.append(Spacer(1, 6))

    def boxed(lines, bg="#f4f8fd", border=BLUE):
        inner = [[Paragraph(x, st["box"])] for x in lines]
        t = Table(inner, colWidths=[W])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)),
                               ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(border)),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 2),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        S.append(t)
        S.append(Spacer(1, 8))

    last = d["last"]
    eq_png, dd_png = make_charts(d, out.parent)

    # ---------------- 封面＋摘要
    S += [Spacer(1, 40 * mm), Paragraph("美股大盤研究　總報告", st["title"]), Spacer(1, 6),
          Paragraph("台股大盤策略移植美股：研究初衷、六輪過程與結論", st["sub"]), Spacer(1, 18 * mm)]
    cover = [["研究日期", "2026-12-10"], ["資料區間", f"S&P 500 1990 起、Nasdaq 100 1999 起，至 {last}"],
             ["研究範圍", "S&P 500、Nasdaq 100；1 倍、2 倍、3 倍 ETF 與組合"],
             ["研究方式", "逐年滾動（每年只用過去資料挑參數）；共六輪"],
             ["程式位置", "Line-Bot 專案 research_us/（分支 claude/cool-hopper-ik39jb）"],
             ["研究性質", "歷史回測研究，尚未實盤；建議先做影子追蹤"]]
    t = Table([[Paragraph(f"<b>{a}</b>", st["cell"]), Paragraph(escape(b), st["cell"])] for a, b in cover],
              colWidths=[30 * mm, W - 30 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(RULE)),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    S += [t, PageBreak()]

    h1("摘要")
    boxed(["<b>一句話結論：</b>台股的參數直接搬到美股沒有用；改成「平日長抱 1 倍、修正期降到 0.25 倍、"
           "確認大底後才小幅加碼到 1.5 倍」，S&amp;P 和 Nasdaq 各半，2000 年起（含網路泡沫與金融海嘯）"
           "年化 <b>9.6%</b>、最大回落 <b>−47%</b>；同期長抱是 8.0%、−69%。"])
    bullets([
        "<b>台股參數在美股輸給長抱。</b>B 用 EMA60 太敏感，美股 V 型修正一再把部位洗出場；底部規則在 2000–02 年的三年空頭裡一再失敗。",
        "<b>美股要用自己的參數。</b>均線要慢很多（EMA150～200），緩衝帶要寬（約 5%）。",
        "<b>美股的報酬大多來自平靜的多頭。</b>修正期全部換現金，會錯過太多上漲；修正期保留一小部分（0.25 倍）最平衡。",
        "<b>槓桿只能用在「確認大底」之後</b>：從一年高點跌至少 20%、站回 EMA20，而且已經站回慢均線。",
        "<b>最大的風險是「長多頭之後的第一次大崩盤」。</b>那時參數只學過多頭，會太積極。「底部門檻至少 20%」這條規則，把網路泡沫期間 Nasdaq 的回落從 −87% 降到 −56%。",
        "<b>不要單押 Nasdaq，也不要長抱 3 倍。</b>2000 年起長抱 3 倍 Nasdaq，中間一度跌掉 99.98%。",
    ])
    h2("各版本一覽（S&P／Nasdaq 各半，2000 年起，含網路泡沫）")
    table([["版本", "年化", "最大回落", "2020 年起 年化／回落"],
           ["長抱 1 倍", "8.0%", "−69%", "15.8%／−31%"],
           ["建議版：修正期 0.25 倍、底部 1.5 倍", "9.6%", "−47%", "16.6%／−20%"],
           ["積極版：修正期 0.5 倍、底部 2.5 倍", "11.3%", "−55%", "21.4%／−27%"],
           ["修正期全現金", "9.1%", "−42%", "16.1%／−18%"],
           ["修正期抱 1 倍", "9.1%", "−79%", "18.5%／−34%"]],
          widths=[W * 0.46, W * 0.14, W * 0.14, W * 0.26], bold_rows=(2,))
    note("以上皆為底部門檻 ≥20% 的版本。Nasdaq 每年套用 S&amp;P 當年挑中的參數，對 Nasdaq 而言是沒看過的資料。報酬以美元計、皆為複利，"
         "已扣交易成本、槓桿 ETF 費用與 30% 股息預扣稅。")
    S.append(Image(str(eq_png), width=W, height=W * 3.1 / 6.8))
    note("圖 1　資產曲線（各半、2000 年初 = 1，對數刻度）。右端數字為累積倍數。")
    S.append(PageBreak())

    # ---------------- 一、研究初衷
    h1("一、研究初衷")
    p("台股大盤策略（B＋I＋底部，程式 index_strategy.py）在台股的表現很好：2006 年起年化 20.0%、最大回落 −28.7%，"
      "同期長抱是 14.4%、−55.8%。這次研究要回答的問題是：")
    bullets(["<b>同一套策略用到美股，有沒有值得研究的效果？</b>",
             "美股有 1 倍、2 倍，還有 3 倍的槓桿 ETF，<b>搭配起來效果會不會更好？</b>",
             "台股和美股的交易時間、漲跌幅限制、市場結構都不同，<b>參數是否需要不同？</b>"])
    p("研究背景與目標：")
    bullets(["打算之後放一部分資金到美股（已開好 IB 帳戶），但不是現在。",
             "兩種都測：台股參數原封不動，以及為美股重新調整的參數。",
             "目標是獲利最大化；從第三輪起，改用「年化 ÷ 最大回落」來挑參數，兼顧風險報酬比。",
             "最初的操作構想：<b>平日持有 1 倍、修正期持有現金、大跌後在底部大力買入 3 倍。</b>"])
    h2("台股策略的原始規則")
    table([["規則", "內容"],
           ["B（趨勢）", "收盤跌破 EMA60 −2% → 全部出場換現金；站回 EMA60 +2% → 買回"],
           ["I（波動加碼）", "B 持有且收盤在 EMA200 之上時，曝險 = 20% ÷ 近 20 日波動，限制在 1～1.5 倍"],
           ["底部", "從一年高點跌 ≥25%，之後收盤站回 EMA20 → 2 倍；回到前高或跌破段內低點 → 結束"],
           ["時點", "T 日收盤判斷，T+1 日收盤執行"]], widths=[W * 0.2, W * 0.8], num_from=9)

    # ---------------- 二、資料與方法
    h1("二、資料與方法")
    table([["項目", "做法"],
           ["指數與 ETF", "S&P 500：^GSPC（訊號）、SPY、SSO（2 倍）、UPRO（3 倍）。Nasdaq 100：QQQ、QLD（2 倍）、TQQQ（3 倍）。來源 FinMind"],
           ["利率", "美國 3 個月國庫券利率（FRED DTB3）：用於現金收益與槓桿借貸成本"],
           ["槓桿 ETF 模擬", "上市前用 1 倍總報酬模擬：L × 日報酬 − (L−1) ×（利率＋0.5%）− 費用 0.91%。"
                         "與實際 ETF 重疊期比較，年度誤差方均根 2 倍約 0.5、3 倍約 1 個百分點"],
           ["成本與稅", "每筆交易 0.05%；1 倍 ETF 股息預扣 30%；現金收益 = 國庫券利率 − 0.5%"],
           ["逐年滾動", "每年初只用過去至少 5 年的資料挑參數，套用一整年，再往前滾。結果最接近真實能拿到的成績"],
           ["挑選標準", "第一、二輪用年化；第三輪起用「年化 ÷ 最大回落」"],
           ["曝險組成", "用 1 倍＋3 倍湊出：例如 1.5 倍 = 75% 1 倍＋25% 3 倍；低於 1 倍時其餘放現金"],
           ["各半組合", "S&P 和 Nasdaq 各 50%，每年初再平衡"],
           ["跨市場檢驗", "Nasdaq 2000 年起每年套用 S&P 當年挑中的參數，用來測沒看過的資料，並涵蓋網路泡沫"]],
          widths=[W * 0.2, W * 0.8], num_from=9)
    note("各表中「年化／回落」指年化報酬率與最大回落。逐年滾動要先累積 5 年資料，所以 S&amp;P 從 1999 年、Nasdaq 從 2005 年開始比較（跨市場檢驗則從 2000 年）。")
    S.append(PageBreak())

    # ---------------- 三、六輪歷程
    h1("三、六輪研究過程")
    rounds = [
        ("第一輪：台股參數原封不動",
         "台股的規則直接套到美股，好不好用？",
         [["做法", "S&P 1994–", "Nasdaq 2000–", "各半 2000–"],
          ["長抱 1 倍", "10.1%／−56%", "7.9%／−83%", "8.0%／−69%"],
          ["長抱 3 倍", "13.5%／−98%", "−4.0%／−99.98%", "5.2%／−99.5%"],
          ["B＋I＋底部（台股參數）", "8.6%／−50%", "7.1%／−68%", "7.1%／−56%"]],
         ["<b>三種做法的年化都輸給長抱。</b>同一套規則在台股每年多賺約 5 個百分點，在美股反而少賺約 1～1.5 個百分點。",
          "輸在 B 太敏感：2010–19 年 S&amp;P 長抱每年 12.8%，B 只有 5.0%。美股的修正大多很短、V 型反彈，每次都賣低買高。",
          "底部規則在真正的大底很有效（2003、2009、2020），但在 2000–02 年三年空頭裡一再觸發又一再失敗。",
          "長抱槓桿 ETF 非常危險：長抱 3 倍 Nasdaq 從 2000 年起是 −4%／年。"]),
        ("第二輪：美股自己的參數＋3 倍",
         "為美股重新挑參數，並把曝險上限放寬到 3 倍，能不能贏長抱？",
         [["做法", "S&P 1999–", "Nasdaq 2005–", "各半 2005–"],
          ["長抱 1 倍", "7.9%／−56%", "14.3%／−53%", "12.2%／−54%"],
          ["B＋I＋底部（分三階段挑）", "11.2%／−42%", "16.5%／−41%", "14.2%／−37%"]],
         ["<b>美股的參數和台股差很多：</b>B 均線 EMA200（台股 EMA60），底部倍數 3 倍（台股 2 倍）。",
          "結果看起來贏長抱，但 B 和 I 這兩個階段是用全部歷史挑出來的，有事後高估，要在下一輪驗證。"]),
        ("第三輪：消除事後高估＋使用者架構",
         "第二輪的成績有多少是真的？「平日 1 倍、修正現金、底部 3 倍」好不好？",
         [["做法", "S&P 1999–", "Nasdaq 2005–", "各半 2005–"],
          ["長抱 1 倍", "7.9%／−56%", "14.3%／−53%", "12.2%／−54%"],
          ["第二輪架構、2,160 組一起挑", "9.3%／−46%", "13.5%／−43%", "11.8%／−44%"],
          ["平日 1 倍、修正現金、底部 3 倍", "8.3%／−54%", "10.7%／−55%", "10.8%／−44%"]],
         ["<b>第二輪有 2～3 個百分點是事後高估。</b>去掉高估後，美股策略的報酬只跟長抱差不多，主要好處是回落淺約 10 個百分點。",
          "修正期全換現金的架構在美股偏弱：美股的長期報酬大多來自平靜的多頭，跳出去再跳回來的成本很高。",
          "用「年化 ÷ 回落」挑，底部倍數幾乎每年都挑 2 倍，不是 3 倍。"]),
        ("第四輪：修正期改抱 1 倍，只在底部轉槓桿",
         "如果修正期也繼續抱 1 倍，只在確認大底時加碼（1.5／2／2.5／3 倍），會不會更好？",
         [["做法", "S&P 1999–", "Nasdaq 2005–", "各半 2005–"],
          ["長抱 1 倍", "7.9%／−56%", "14.3%／−53%", "12.2%／−54%"],
          ["現金版（修正期現金）", "7.7%／−54%", "10.2%／−55%", "10.1%／−37%"],
          ["B 閘門版（修正期 1 倍）", "9.4%／−68%", "19.1%／−53%", "16.0%／−54%"],
          ["不看 B 版", "6.1%／−80%", "17.3%／−60%", "14.6%／−61%"]],
         ["<b>修正期改抱 1 倍，報酬明顯改善</b>，各半比長抱多 3.8 個百分點，但回落回到跟長抱一樣深。",
          "底部加碼一定要等站回慢均線（B 閘門）；不看 B 的版本在長空頭裡一再接刀。",
          "Nasdaq 從 2005 年起比較，<b>沒有經過網路泡沫的考驗</b>，下一輪補測。"]),
        ("第五輪：修正期曝險折衷＋Nasdaq 經過網路泡沫",
         "修正期抱 0～1 倍之間哪個最好？Nasdaq 從 2000 年起（套 S&P 參數）撐得住嗎？",
         [["各半 2000–", "年化", "最大回落"],
          ["長抱 1 倍", "8.0%", "−69%"],
          ["修正期 0.25 倍", "9.1%", "−65%"],
          ["修正期 0.5 倍", "9.9%", "−70%"],
          ["修正期 1 倍", "9.4%", "−85%"]],
         ["<b>網路泡沫撐不住：</b>Nasdaq 每個版本的回落都比長抱更深（−87%～−94%）。",
          "原因是 2000、2001 年能用來挑參數的只有 1994–98 年的大多頭，所以挑到「跌 10% 就上 3 倍」，每次反彈都被當成底部。",
          "S&amp;P 修正期抱 0.25 倍，報酬和回落都贏長抱（9.3%／−40% vs 7.9%／−56%）。"]),
        ("第六輪：底部門檻至少 20%＋壓力測試",
         "從邏輯加一條安全規則：跌 10% 只是一般修正，不算底部。效果如何？",
         [["各半 2000–", "不限門檻", "門檻 ≥20%"],
          ["長抱 1 倍", "8.0%／−69%", "8.0%／−69%"],
          ["修正期 0.25 倍", "9.1%／−65%", "9.6%／−47%"],
          ["修正期 0.5 倍", "9.9%／−70%", "11.3%／−55%"],
          ["修正期 1 倍", "9.4%／−85%", "9.1%／−79%"]],
         ["<b>只加這一條規則，報酬和回落同時改善。</b>2000、2001 年挑中的底部倍數全部變成 1.5 倍。",
          "Nasdaq 2000 年起（修正期 0.25 倍）：最大回落從 −87% 降到 −56%，年化 11.3%（長抱 7.9%）。",
          "修正期抱 1 倍加了規則也還是最差：長空頭中全程抱著，是回落的主要來源。"]),
    ]
    for title, q, rows, learn in rounds:
        start = len(S)
        S.append(Paragraph(escape(title), st["h2"]))
        S.append(Paragraph(f"<b>問題：</b>{escape(q)}", st["p"]))
        nc = len(rows[0])
        table(rows, widths=[W * 0.4] + [W * 0.6 / (nc - 1)] * (nc - 1))
        bullets(learn)
        S.append(Spacer(1, 6))
        S[start:] = [KeepTogether(S[start:])]
    S.append(PageBreak())

    # ---------------- 四、最終結論
    h1("四、最終結論")
    p("六輪下來，美股和台股最大的差別是：<b>美股的長期報酬大多來自平靜、緩慢的多頭</b>。"
      "美股市場大、成分股分散，不像台股有台積電一家佔很大權重，漲勢比較平穩，修正也多半短而急。因此：")
    bullets(["<b>不要在修正期全部離場。</b>保留 0.25 倍，既不會錯過 V 型反彈，又能避開長空頭的大部分跌幅。",
             "<b>B 要慢、要寬：</b>EMA150、緩衝帶 5%，不被一般修正洗出場。",
             "<b>槓桿只用在確認大底之後，而且不要用太多。</b>底部倍數比修正期曝險更影響最壞情況。",
             "<b>規則要能撐過「第一次大崩盤」。</b>不能只靠歷史資料挑參數，要加上從邏輯訂的安全規則：底部門檻至少 20%。",
             "<b>分散到兩個指數。</b>各半的回落明顯比單押 Nasdaq 淺。"])
    S.append(Image(str(dd_png), width=W, height=W * 3.1 / 6.8))
    note("圖 2　距前高的回落（各半、2000 年起）。灰線是長抱；建議版在 2000–02 和 2008 年的回落都明顯比長抱淺。")
    h2("壓力測試：用今天選中的參數，跑過去四段大跌（各段最大回落）")
    table([["版本", "指數", "2000–02 網路泡沫", "2007–09 金融海嘯", "2020 疫情", "2022 升息"],
           ["長抱 1 倍", "S&P", "−48%", "−56%", "−34%", "−25%"],
           ["長抱 1 倍", "Nasdaq", "−83%", "−53%", "−29%", "−35%"],
           ["建議版（0.25 倍＋底部 1.5 倍）", "S&P", "−19%", "−20%", "−15%", "−14%"],
           ["建議版（0.25 倍＋底部 1.5 倍）", "Nasdaq", "−60%", "−33%", "−18%", "−17%"],
           ["積極版（0.5 倍＋底部 2.5 倍）", "S&P", "−28%", "−32%", "−21%", "−17%"],
           ["積極版（0.5 倍＋底部 2.5 倍）", "Nasdaq", "−79%", "−46%", "−21%", "−23%"]],
          widths=[W * 0.32, W * 0.12] + [W * 0.14] * 4, num_from=2, bold_rows=(3, 4))
    note("這些參數是用包含這四段大跌的資料挑出來的，所以結果偏樂觀。S&amp;P 在四段大跌中都能守在 −20% 左右；"
         "Nasdaq 遇到網路泡沫那種三年長空頭，任何版本都很痛。")
    h2("如果今天發生類似網路泡沫的崩盤？")
    p("2000 年的 Nasdaq 是估值極端（本益比上百）加上大量沒有獲利的公司，跌了 83%、花了 15 年才回到前高。"
      "今天 Nasdaq 的權重股大多有龐大的實際獲利，要重演同等幅度，大概需要「AI 投資潮整體破滅、大型科技股獲利同時大幅下修」。"
      "機率不高，但不是零；建議版即使遇上，Nasdaq 那一半在歷史上也是 −60%，所以要以「各半」來分散。")
    S.append(PageBreak())

    # ---------------- 五、建議規則
    h1("五、建議的實戰版本（規則卡）")
    boxed([
        "<b>標的：</b>S&amp;P 500 和 Nasdaq 100 各半。1 倍用 SPY／QQQ，加碼用 UPRO／TQQQ。每年初再平衡回 50:50。",
        "<b>平日：</b>100% 1 倍。",
        "<b>修正期（B 出場）：</b>收盤跌破 EMA150 超過 5% → 降到 0.25 倍（25% 1 倍＋75% 現金或短期國庫券 ETF）。",
        "<b>回到平日（B 買回）：</b>收盤站回 EMA150 以上 5% → 回到 100% 1 倍。",
        "<b>底部加碼：</b>從一年高點跌 ≥20%，之後收盤站回 EMA20，而且 B 已經站回 → 加碼到 1.5 倍（75% 1 倍＋25% 3 倍）。",
        "<b>底部結束：</b>回到這段跌勢之前的高點，或跌破這段的最低點 → 3 倍部位換回 1 倍。",
        "<b>時點：</b>美股收盤後判斷，下一個交易日收盤前後執行。兩個指數各自判斷。",
        "<b>歷史表現（2000 年起）：</b>年化 9.6%、最大回落 −47%；長抱 8.0%、−69%。",
    ])
    p("<b>想要更高報酬：</b>修正期改抱 0.5 倍、底部加碼到 2.5 倍（25% 1 倍＋75% 3 倍）。2000 年起 11.3%／−55%，"
      "2020 年起 21.4%／−27%；但如果再遇到網路泡沫，Nasdaq 那一半可能跌掉 79%。")
    h2("S&P 每年選中的參數（建議版，底部門檻 ≥20%）")
    rows = [["年", "B 均線", "緩衝帶", "底部門檻", "底部倍數", "S&P 當年報酬"]]
    for r in d[("picks", 0.25)].itertuples(index=False):
        kv = dict(x.split("=") for x in str(r[1]).split("、"))
        rows.append([str(r[0]), f"EMA{kv['ema_b']}", f"{float(kv['band']) * 100:g}%", f"跌 {kv['dd']}%",
                     f"{kv['bottom_lever']} 倍", f"{r[2]:.1f}%"])
    table(rows, widths=[W / 6] * 6, pad=1.2)
    note("每年只用當年以前的資料挑選，「S&amp;P 當年報酬」是 S&amp;P 這一半當年的策略報酬。早期參數變動大；"
         "2012 年起穩定在 EMA150、緩衝帶 5%、門檻跌 20%、底部 1.5 倍，也就是規則卡的版本。")
    S.append(PageBreak())

    # ---------------- 六、限制
    h1("六、限制與注意事項")
    h2("研究本身的限制")
    bullets(["3 倍 ETF 在 2009／2010 年以前、2 倍 ETF 在 2006 年以前為模擬；重疊期年度誤差約 1 個百分點。",
             "以收盤價成交，沒有模擬跳空與盤中滑價。",
             "股息預扣稅一律 30%；沒有計入台灣端稅負與新台幣匯率變動。",
             "「底部門檻至少 20%」是看過第五輪結果後才提出的。理由來自邏輯（跌 10% 只是一般修正），但仍有一點事後成分。",
             "不同修正期曝險之間的結果不是平滑變化（0.25、0.5、0.75 倍高低跳動），代表每年挑到哪一組有運氣成分，不能只看單一數字。",
             "超額報酬集中在少數幾次大底（2003、2009、2020、2023）。未來少一兩次大底，優勢就會縮小。",
             "壓力測試用的是今天的參數，而今天的參數是用包含那些大跌的資料挑出來的，結果偏樂觀。"])
    h2("實盤前要確認的事（不在回測範圍內）")
    bullets(["<b>3 倍 ETF 的風險：</b>每日重設造成的波動損耗、極端單日大跌（−33% 以上）可能讓 3 倍部位大幅受損。建議版的 3 倍部位最多只佔 25%。",
             "<b>稅務：</b>美股股息預扣 30%；非美國居民持有美國資產可能有遺產稅問題，金額大時建議先諮詢。也可以評估在愛爾蘭註冊的 UCITS ETF。",
             "<b>匯率：</b>報酬以美元計，換回新台幣會受匯率影響。",
             "<b>執行紀律：</b>規則在長空頭裡會連續看起來「錯」很多次，要事先決定好照規則做。"])
    h1("七、下一步")
    bullets(["<b>影子追蹤：</b>比照台股的做法，把建議版接上 LINE 通知，每天照規則記錄訊號，但先不下單；跑一段時間，確認訊號與回測一致，再決定是否投入資金。",
             "每年初重新跑一次逐年滾動，確認選中的參數有沒有改變。",
             "實盤時先用小額度，確認 IB 下單、再平衡、稅務都順暢。"])
    h1("附錄：檔案索引")
    table([["檔案", "內容"],
           ["美股大盤研究總報告_20261210.pdf", "本報告"],
           ["各輪報告／us_r1～r6_summary_20261210.md", "各輪總結（白話說明）"],
           ["各輪報告／us_r1～r6_20261210.md", "各輪完整數字（逐年選中參數、各期間表現）"],
           ["各輪報告／設計與計畫文件", "研究設計（初版、第三輪）與實作計畫"],
           ["原始程式／research_us.zip", "研究程式與測試（Python）；重跑方式見各 study 檔開頭"],
           ["raw_data／us_raw.zip", f"FinMind 美股日資料與 FRED 國庫券利率（至 {last}），含 sha256 清單"]],
          widths=[W * 0.45, W * 0.55], num_from=9)
    note("重跑：python -m research_us.study6 --raw us_raw --out-dir reports；本報告：python -m research_us.report_pdf --raw us_raw --out 報告.pdf")

    def deco(c, doc):
        c.saveState()
        c.setFont(FONT, 8)
        c.setFillColor(colors.HexColor(INK2))
        if doc.page > 1:
            c.drawString(18 * mm, 10 * mm, "美股大盤研究　總報告（2026-12-10）")
            c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"第 {doc.page} 頁")
        c.restoreState()

    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=17 * mm, title="美股大盤研究 總報告", author="Line-Bot research_us")
    doc.build(S, onFirstPage=deco, onLaterPages=deco)
    for pth in (eq_png, dd_png):
        pth.unlink()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache")
    a = ap.parse_args()
    cache = Path(a.cache) if a.cache else None
    if cache and cache.exists():
        d = pickle.loads(cache.read_bytes())
    else:
        d = chart_data(Path(a.raw))
        if cache:
            cache.write_bytes(pickle.dumps(d))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    build_pdf(d, out)
    print(out)


if __name__ == "__main__":
    main()
