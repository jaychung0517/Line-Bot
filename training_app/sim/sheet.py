"""模擬下單的試算表：欄位轉換、記憶體版與 Google Sheets 版存取、表頭遷移、找／建試算表。

試算表是唯一的資料來源：每列一筆模擬交易，欄位順序固定為 HEADER。
寫入用 USER_ENTERED（日期、數字會被試算表辨識），代碼前加 ' 保留開頭的 0。
"""
from __future__ import annotations

import io
import re
from datetime import date

from sim.rules import Trade

HEADER = ["日期", "代碼", "名稱", "型態／理由", "備註", "買入價", "賣出日期", "賣出價", "報酬率"]
OLD_HEADER = ["日期", "代碼", "型態／理由", "備註"]
TEST_NAME = "模擬下單_測試"
LIVE_NAME = "我的觀察清單"
SUBFOLDER = "V2_影子掃描"
PENDING_BUY = "待開盤"
PENDING_SELL = "待收盤"

FOLDER_MIME = "application/vnd.google-apps.folder"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

_YMD = re.compile(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:\s.*)?$")
_MDY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})(?:\s.*)?$")
_MD = re.compile(r"^(\d{1,2})/(\d{1,2})$")
_CODE = re.compile(r"^\d{1,6}[A-Z]?$")


# ── 欄位轉換 ──────────────────────────────────────────────

def _slash(d: str | None) -> str:
    return d.replace("-", "/") if d else ""


def _num(x: float) -> str:
    return f"{x:.10g}"


def trade_to_row(t: Trade) -> list[str]:
    sell_price = "" if not t.sell_date else (PENDING_SELL if t.sell_price is None else _num(t.sell_price))
    return [
        _slash(t.click),
        "'" + t.code,
        t.name or "",
        t.tag or "",
        t.note or "",
        PENDING_BUY if t.buy_price is None else _num(t.buy_price),
        _slash(t.sell_date),
        sell_price,
        "" if t.ret is None else f"{t.ret:+.2f}%",
    ]


def _date(s: str, today: str) -> str | None:
    s = (s or "").strip()
    try:
        if m := _YMD.match(s):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := _MDY.match(s):
            return date(int(m[3]), int(m[1]), int(m[2])).isoformat()
        if m := _MD.match(s):
            ref = date.fromisoformat(today)
            d = date(ref.year, int(m[1]), int(m[2]))
            return (d if d <= ref else d.replace(year=ref.year - 1)).isoformat()
    except ValueError:
        return None
    return None


def _code(s: str) -> str | None:
    s = (s or "").strip().lstrip("'").upper()
    if not _CODE.match(s):
        return None
    digits = len(s) - (1 if s[-1].isalpha() else 0)
    return "0" * max(0, 4 - digits) + s


def _price(s: str) -> float | None:
    s = (s or "").strip().replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _pct(s: str) -> float | None:
    return _price((s or "").strip().rstrip("%"))


def row_to_trade(row: list, rownum: int, today: str) -> Trade | None:
    """試算表一列 → Trade；日期或代碼認不出來回傳 None（該列不顯示、也不會被寫到）。"""
    cells = [str(c) if c is not None else "" for c in row] + [""] * len(HEADER)
    click, code = _date(cells[0], today), _code(cells[1])
    if click is None or code is None:
        return None
    return Trade(click=click, code=code, name=cells[2].strip(), tag=cells[3].strip(), note=cells[4].strip(),
                 buy_price=_price(cells[5]), sell_date=_date(cells[6], today), sell_price=_price(cells[7]),
                 ret=_pct(cells[8]), row=rownum)


# ── 存取 ────────────────────────────────────────────────

class MemoryStore:
    """測試與示範模式用：列的 list，第 1 列是表頭（列號 1 起算，同試算表）。"""

    def __init__(self, rows=None):
        self.rows = [list(r) for r in (rows or [])]

    def read_rows(self) -> list[list[str]]:
        return [list(r) for r in self.rows]

    def append_row(self, values) -> None:
        self.rows.append(list(values))

    def update_row(self, rownum: int, values) -> None:
        while len(self.rows) < rownum:
            self.rows.append([])
        self.rows[rownum - 1] = list(values)

    def delete_row(self, rownum: int) -> None:
        del self.rows[rownum - 1]

    def clear_data(self) -> None:
        del self.rows[1:]

    def write_header(self, values) -> None:
        if self.rows:
            self.rows[0] = list(values)
        else:
            self.rows.append(list(values))

    def insert_column(self, index: int) -> None:
        for r in self.rows:
            if len(r) >= index:
                r.insert(index, "")


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


class GoogleSheetStore:
    """Sheets v4：只動第一個分頁。"""

    def __init__(self, sheets, spreadsheet_id: str):
        self.api, self.id = sheets.spreadsheets(), spreadsheet_id
        self._tab = None

    def _sheet(self) -> tuple[int, str]:
        if self._tab is None:
            meta = self.api.get(spreadsheetId=self.id, fields="sheets.properties(sheetId,title)").execute()
            p = meta["sheets"][0]["properties"]
            self._tab = (p["sheetId"], p["title"])
        return self._tab

    def _range(self, a1: str) -> str:
        title = self._sheet()[1].replace("'", "''")
        return f"'{title}'!{a1}"

    def _batch(self, request: dict) -> None:
        self.api.batchUpdate(spreadsheetId=self.id, body={"requests": [request]}).execute()

    def read_rows(self) -> list[list[str]]:
        got = self.api.values().get(spreadsheetId=self.id, range=self._range("A1:I")).execute()
        return [[str(c) for c in r] for r in got.get("values", [])]

    def append_row(self, values) -> None:
        self.api.values().append(spreadsheetId=self.id, range=self._range("A1"), valueInputOption="USER_ENTERED",
                                 insertDataOption="INSERT_ROWS", body={"values": [list(values)]}).execute()

    def update_row(self, rownum: int, values) -> None:
        a1 = f"A{rownum}:{_col(len(values))}{rownum}"
        self.api.values().update(spreadsheetId=self.id, range=self._range(a1), valueInputOption="USER_ENTERED",
                                 body={"values": [list(values)]}).execute()

    def delete_row(self, rownum: int) -> None:
        self._batch({"deleteDimension": {"range": {"sheetId": self._sheet()[0], "dimension": "ROWS",
                                                   "startIndex": rownum - 1, "endIndex": rownum}}})

    def clear_data(self) -> None:
        n = len(self.read_rows())
        if n > 1:
            self._batch({"deleteDimension": {"range": {"sheetId": self._sheet()[0], "dimension": "ROWS",
                                                       "startIndex": 1, "endIndex": n}}})

    def write_header(self, values) -> None:
        self.update_row(1, values)

    def insert_column(self, index: int) -> None:
        self._batch({"insertDimension": {"range": {"sheetId": self._sheet()[0], "dimension": "COLUMNS",
                                                   "startIndex": index, "endIndex": index + 1},
                                         "inheritFromBefore": index > 0}})


def ensure_header(store) -> None:
    rows = store.read_rows()
    head = [c.strip() for c in rows[0]] if rows else []
    while head and not head[-1]:
        head.pop()
    if head == HEADER:
        return
    if not head:
        store.write_header(HEADER)
    elif head == OLD_HEADER:
        store.insert_column(2)
        store.write_header(HEADER)
    else:
        raise ValueError(f"試算表表頭不符，預期 {'、'.join(HEADER)}；實際 {'、'.join(head)}")


# ── 找／建試算表 ─────────────────────────────────────────

def _bytes_media(data: bytes, mime: str):
    from googleapiclient.http import MediaIoBaseUpload
    return MediaIoBaseUpload(io.BytesIO(data), mimetype=mime, resumable=False)


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _find(files, parent: str, name: str, mime: str) -> dict | None:
    q = f"'{_q(parent)}' in parents and name = '{_q(name)}' and mimeType = '{mime}' and trashed = false"
    got = files.list(q=q, fields="files(id,webViewLink)").execute().get("files", [])
    return got[0] if got else None


def open_store(drive, sheets, folder_id: str, mode: str, create: bool = True, media=_bytes_media,
               check_header: bool = True):
    """回傳 (GoogleSheetStore, webViewLink)；create=False 且找不到回傳 None。check_header=False 不檢查／遷移表頭。"""
    if mode not in ("test", "live"):
        raise ValueError(f"SIM_SHEET_MODE 只能是 test 或 live，收到 {mode!r}")
    name = TEST_NAME if mode == "test" else LIVE_NAME
    files = drive.files()
    sub = _find(files, folder_id, SUBFOLDER, FOLDER_MIME)
    if sub is None:
        if not create:
            return None
        sub = files.create(body={"name": SUBFOLDER, "mimeType": FOLDER_MIME, "parents": [folder_id]},
                           fields="id").execute()
    f = _find(files, sub["id"], name, SHEET_MIME)
    if f is None:
        if not create:
            return None
        f = files.create(body={"name": name, "mimeType": SHEET_MIME, "parents": [sub["id"]]},
                         media_body=media((",".join(HEADER) + "\n").encode("utf-8"), "text/csv"),
                         fields="id,webViewLink").execute()
    store = GoogleSheetStore(sheets, f["id"])
    if check_header:
        ensure_header(store)
    return store, f.get("webViewLink") or f"https://docs.google.com/spreadsheets/d/{f['id']}/edit"


def drive_and_sheets(client_id: str, client_secret: str, refresh_token: str):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    cred = Credentials(None, refresh_token=refresh_token, token_uri="https://oauth2.googleapis.com/token",
                       client_id=client_id, client_secret=client_secret, scopes=SCOPES)
    return (build("drive", "v3", credentials=cred, cache_discovery=False),
            build("sheets", "v4", credentials=cred, cache_discovery=False))
