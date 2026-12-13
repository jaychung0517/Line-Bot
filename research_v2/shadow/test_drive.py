from research_v2.shadow.drive import REPORT_FOLDER, SUBFOLDER, WATCHLIST, ensure_watchlist, html_to_pdf, upload_files


class Exec:
    def __init__(self, v):
        self.v = v

    def execute(self):
        return self.v


class Files:
    def __init__(self):
        self.items, self.updated, self.deleted, self.n = [], [], [], 0

    def list(self, q, fields):
        parent = q.split("'")[1]
        name = q.split("name = '")[1].split("'")[0]
        return Exec({"files": [i for i in self.items if i["parent"] == parent and i["name"] == name]})

    def create(self, body, fields, media_body=None):
        self.n += 1
        self.items.append({"id": f"id{self.n}", "name": body["name"], "parent": body["parents"][0],
                           "mime": body.get("mimeType")})
        return Exec({"id": f"id{self.n}", "webViewLink": f"link{self.n}"})

    def update(self, fileId, media_body, fields=None):
        self.updated.append(fileId)
        return Exec({"id": fileId, "webViewLink": f"link-{fileId}"})

    def export(self, fileId, mimeType):
        return Exec(b"%PDF" if mimeType == "application/pdf" else "日期,代碼\n12/3,2330\n".encode())

    def delete(self, fileId):
        self.deleted.append(fileId)
        self.items = [i for i in self.items if i["id"] != fileId]
        return Exec({})


class Service:
    def __init__(self):
        self.f = Files()

    def files(self):
        return self.f


def media(path, mimetype, resumable):
    return path


def test_create_then_update(tmp_path):
    p = tmp_path / "signals.csv"
    p.write_text("a")
    s = Service()
    first = upload_files(s, [p], "ROOT", media_cls=media)
    second = upload_files(s, [p], "ROOT", media_cls=media)
    assert first["signals.csv"][0] == "created" and second["signals.csv"][0] == "updated"
    assert sum(1 for i in s.f.items if i["name"] == SUBFOLDER) == 1


def bm(data, mime):
    return data


def test_watchlist_created_once():
    s = Service()
    a = ensure_watchlist(s, "ROOT", media=bm)
    b = ensure_watchlist(s, "ROOT", media=bm)
    assert a["created"] and not b["created"] and a["id"] == b["id"]
    assert sum(1 for i in s.f.items if i["name"] == WATCHLIST) == 1


def test_pdf_goes_to_report_folder_and_temp_doc_deleted():
    s = Service()
    link1 = html_to_pdf(s, "<p>x</p>", "ROOT", "週報_2026-W49.pdf", media=bm)
    link2 = html_to_pdf(s, "<p>y</p>", "ROOT", "週報_2026-W49.pdf", media=bm)
    folder = next(i["id"] for i in s.f.items if i["name"] == REPORT_FOLDER)
    pdfs = [i for i in s.f.items if i["name"] == "週報_2026-W49.pdf"]
    assert len(pdfs) == 1 and pdfs[0]["parent"] == folder and len(s.f.deleted) == 2
    assert link1.startswith("link") and link2 == f"link-{pdfs[0]['id']}"
    assert not any(i["name"].startswith("_tmp_") for i in s.f.items)
