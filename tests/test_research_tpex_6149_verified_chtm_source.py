"""Pure synthetic tests: official HTML action, fixed six dates, no HTTP."""
import io,json,zipfile
import pytest
import research_backtest.tpex_6149_verified_chtm_source as m

def synthetic_archive(monkeypatch):
    page=b'<input type="text" name="date" data-start="20080409"><script>tables.init({pattern:API_PATTERN,action:"afterTrading/chtm"});</script>'
    source={}
    logs=[]
    for i in range(1,8):
        if i==1:
            raw=page
            kind="official_status_page"
        else:
            month=m.DATES[:0]  # docs only, the issuer-month source is independently frozen
            months=("2007/10/01","2007/11/01","2008/06/01",
                    "2008/07/01","2008/08/01","2008/09/01")
            kind="monthly_code_6149_"+months[i-2]
            if i==7:
                dates=[f"97/09/{d:02d}" for d in (1,2,3,4,5,8,9,10)]
                data=[[d,"60","110","1.84","1.84","1.84","1.84","0","17"] for d in dates]
            else:
                data=[["97/01/01","0","0","--","--","--","--","0","0"]]
            raw=m.canon({"code":"6149","name":"禾鴻","stat":"ok",
                         "tables":[{"title":"個股日成交資訊","data":data}]})
        path=f"official_original/response_{i:02d}.bin"
        source[path]=raw
        logs.append({"source":path,"kind":kind,"http":200,
                     "sha256":m.sha(raw),"bytes":len(raw)})
    manifest={"requested":7,"blocked":False,"originals":logs,
              **{key:False for key in m.PARENT_UNVERIFIED}}
    source.update({"manifest.json":m.canon(manifest),"quality_gate.json":m.canon({}),
                   "independent_qa.json":m.canon({})})
    o=io.BytesIO()
    with zipfile.ZipFile(o,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,blob in source.items():z.writestr(name,blob)
    data=o.getvalue()
    monkeypatch.setattr(m,"SOURCE_ZIP_SHA",m.sha(data))
    monkeypatch.setattr(m,"SOURCE_PAGE_SHA",m.sha(page))
    return data

def test_invalid_pinned_archive_refused():
    with pytest.raises(ValueError,match="source|SHA|ZIP"):
        m.pinned_source(b"fake")

def test_6149_official_html_and_8_september_quotes(monkeypatch):
    archive=synthetic_archive(monkeypatch)
    months=m.pinned_source(archive)
    assert months["2008/09/01"]["official_rows"]==8
    assert months["2008/09/01"]["last"]["roc_day"]=="97/09/10"
    assert months["2008/09/01"]["issuer_printed_name"]=="禾鴻"

def test_hardcoded_six_date_whitelist_and_endpoint():
    assert len(m.DATES)==6
    assert "afterTrading/chtm" in m.status_url("2008/09/11")
    with pytest.raises(ValueError):m.status_url("2008/09/13")

def test_six_original_status_responses_replay(monkeypatch,tmp_path):
    archive=synthetic_archive(monkeypatch)
    called=[]
    def getter(u):
        called.append(u)
        return 200,m.canon({"stat":"ok","tables":[
            {"title":"停止交易","fields":["代碼"],"data":[["6149","禾鴻","停止交易"]]}]})
    root=tmp_path/"official"
    x=m.collect(archive,root,getter=getter,sleep=lambda n:None)
    assert x["performed"]==6
    assert x["with_6149_status_row"]==6
    assert len(called)==6
    assert m.verify(archive,root)["source_bytes_replayed"]
    assert x["exact_6149_halt_effective_day_verified"] is False
    p=root/x["status_entries"][0]["source"]
    p.write_bytes(b"tampered")
    assert m.verify(archive,root)["status"]=="STOP_ERROR"

def test_blocked_response_stop_all(monkeypatch,tmp_path):
    archive=synthetic_archive(monkeypatch)
    for code in (403,429):
        root=tmp_path/str(code)
        x=m.collect(archive,root,getter=lambda u:(code,b""),sleep=lambda n:None)
        assert x["performed"]==1
        assert x["blocked"] is True
        assert m.verify(archive,root)["status"]=="STOP_SOURCE_BLOCKED"

def test_empty_200_does_not_confirm_suspension(monkeypatch,tmp_path):
    archive=synthetic_archive(monkeypatch)
    root=tmp_path/"no-row"
    x=m.collect(archive,root,getter=lambda u:(200,m.canon({"stat":"ok","tables":[{"title":"status","data":[]}]})),sleep=lambda n:None)
    assert x["with_6149_status_row"]==0
    assert x["exact_6149_halt_effective_day_verified"] is False
    assert m.verify(archive,root)["source_bytes_replayed"]
