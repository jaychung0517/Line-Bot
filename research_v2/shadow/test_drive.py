from research_v2.shadow.drive import SUBFOLDER, upload_files


class Exec:
    def __init__(self, v):
        self.v = v

    def execute(self):
        return self.v


class Files:
    def __init__(self):
        self.items, self.updated, self.n = [], [], 0

    def list(self, q, fields):
        parent = q.split("'")[1]
        name = q.split("name = '")[1].split("'")[0]
        return Exec({"files": [i for i in self.items if i["parent"] == parent and i["name"] == name]})

    def create(self, body, fields, media_body=None):
        self.n += 1
        self.items.append({"id": f"id{self.n}", "name": body["name"], "parent": body["parents"][0]})
        return Exec({"id": f"id{self.n}"})

    def update(self, fileId, media_body):
        self.updated.append(fileId)
        return Exec({"id": fileId})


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
