import io
import json
import zipfile

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import audit, run


def blob(files):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED) as z:
        for name,raw in files.items():
            z.writestr(name,raw)
    return b.getvalue()


def calendar(*dates):
    return audit.canonical({"status":200,"data":[{"date":d} for d in dates]})


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_path=Path(tmp.name)

    def test_calendar_uses_source_including_saturday_and_cutoff(self):
        days=["2018-03-31",audit.LAST]
        src=calendar(*days,"2026-11-16")
        assert audit.calendar_days(src,audit.digest(audit.canonical(days)))==days
        with self.assertRaises(ValueError):
            audit.calendar_days(calendar(*days,days[-1]),audit.digest(audit.canonical(days)))


    def test_two_zip_wrappers_and_manifest_mismatch(self):
        files={"raw/d.json":b"123"}
        body={"files":[{"path":"raw/d.json","sha256":audit.digest(b"123"),"bytes":3}]}
        drive=blob({**files,"_backup_integrity.json":json.dumps(body)})
        assert audit.payload_hash(audit.checked_zip(drive))==audit.payload_hash(audit.checked_zip(blob(files)))
        with self.assertRaises(ValueError):
            audit.checked_zip(blob({"raw/d.json":"124","_backup_integrity.json":json.dumps(body)}))


    def test_daily_bar_excludes_preopen_and_flags_incomplete_grid(self):
        d=audit.LAST
        data=[{"date":d+" 09:00:00","TAIEX":42}]+[{"date":d+" "+t,"TAIEX":100} for t in audit.REGULAR]
        def replay(rows):
            raw=audit.canonical({"status":200,"data":rows})
            ref={"original_raw_sha256":audit.digest(raw),"source_day":d,"row_count":len(rows),
                 "official_133000_close_candidate":100,"source_archive_run_id":"1"}
            return audit.market_bar(raw,d,ref)
        assert replay(data)["ohlc"]==[100,100,100,100]
        assert replay(data[2:])["ohlc"] is None
        with self.assertRaises(ValueError):
            replay(data+[data[1]])


    def test_official_named_price_and_distinct_actual_trade_session(self):
        price=b'[{"Date":"1151113","OpeningIndex":"11","HighestIndex":"14","LowestIndex":"10","ClosingIndex":"12"}]'
        sess=b'[{"Date":"1151113","TradeVolume":"88","TradeValue":"100","Transaction":"20","TAIEX":"12"}]'
        state={"market":{audit.LAST:{"ohlc":[11,14,10,12],"close":12,"rows":3241}},"stocks":{},
               "official":{"price":{},"sessions":{}},"official_sources":{}}
        audit.record_official(state,"price",price,audit.PRICE,"2026-11-27")
        assert not audit.quality(state,[audit.LAST])["market_accepted"]
        audit.record_official(state,"sessions",sess,audit.SESSIONS,"2026-11-27")
        q=audit.quality(state,[audit.LAST])
        assert q["market_accepted"] and q["official_joint_days"]==1 and not q["strategy_or_backtest_started"]
        state["market"][audit.LAST]["close"]=12.1
        assert audit.quality(state,[audit.LAST])["official_close_failures"]==[audit.LAST]
        with self.assertRaises((KeyError,ValueError)):
            audit.official_rows(sess,"price")


    def test_duplicate_official_and_wrong_month_are_rejected(self):
        row={"Date":"1151113","TradeVolume":"42","TradeValue":"100","Transaction":"1","TAIEX":"12"}
        with self.assertRaises(ValueError):
            audit.official_rows(audit.canonical([row,row]),"sessions")
        with self.assertRaises(ValueError):
            audit.record_official({},"sessions",audit.canonical([row]),"source","2026-11-27","2016-11")


    def test_actual_export_and_cp950_csv(self):
        raw='"市場成交資訊"\n日期,成交股數,成交金額,成交筆數,發行量加權股價指數,漲跌點數\n115/11/13,10,20,1,"43,675.12",5\n'.encode("cp950")
        assert audit.official_rows(raw,"sessions")=={audit.LAST:43675.12}
        data={"stat":"OK","fields":["日期","開盤指數","最高指數","最低指數","收盤指數"],
              "data":[["115/11/13","10","14","9","12"]]}
        assert audit.official_rows(audit.canonical(data),"price")=={audit.LAST:[10,14,9,12]}


    def test_quota_has_global_550_ceiling_and_fails_closed(self):
        with patch.object(run,"get_quota_usage",return_value={"user_count":549,"api_request_limit":1500}):
            self.assertEqual(run.quota("test")["max_shared"],550)
        class Missing:
            def get(self,_): return None
        with patch.object(run,"get_quota_usage",side_effect=RuntimeError), patch.object(run,"read_url") as getter:
            with self.assertRaises(RuntimeError):
                run.get_calendar(Missing(),{"name":"missing"},None,True)
            getter.assert_not_called()


    def test_finmind_unused_when_verified_calendar_already_available(self):
        tmp_path=self.tmp_path
        member=calendar(audit.LAST)
        raw=blob({audit.CALSRC:member})
        (tmp_path/"source.zip").write_bytes(raw)
        item={"name":"source.zip","sha256":audit.digest(raw),"member_sha256":audit.digest(member)}
        with patch.object(run,"quota") as check:
            self.assertEqual(run.get_calendar(run.Local(tmp_path),item,None,True),(member,0))
            check.assert_not_called()


    def test_stock_empty_is_review_and_duplicate_dates_fail(self):
        raw=audit.canonical({"status":200,"data":[]})
        ref={"raw_response_bytes":len(raw),"raw_response_sha256":audit.digest(raw),"state":"SOURCE_REVIEW_REQUIRED",
             "source_observed":{"source_rows":0,"unpriced_or_inconsistent_bars":0,"priced_valid_source_bars":0}}
        assert audit.stock_record(raw,"1111",ref,"2016",set())["review"]
        rows=[dict(date="2016-01-04",stock_id="1111",open=1,max=1,min=1,close=1,Trading_Volume=1,Trading_money=1)]*2
        raw=audit.canonical({"status":200,"data":rows})
        ref.update(raw_response_bytes=len(raw),raw_response_sha256=audit.digest(raw))
        with self.assertRaises(ValueError):
            audit.stock_record(raw,"1111",ref,"2016",{"2016-01-04"})


    def test_checkpoint_restores_without_original_artifact_and_detects_tampering(self):
        tmp_path=self.tmp_path
        d=audit.LAST
        config={"calendar":{"dates_sha256":audit.digest(audit.canonical([d]))},"batches":[]}
        state=run.initial(calendar(d),config,0)
        store=run.Local(tmp_path)
        out=tmp_path/"out"
        run.publish(state,[d],store,"2026112900","1",out,0)
        assert run.restore(run.Local(tmp_path),config)==state
        archive=next(tmp_path.glob("*.zip"))
        files=audit.checked_zip(archive.read_bytes())
        files["quality.json"]=b'{}'
        archive.write_bytes(blob(files))
        with self.assertRaises(ValueError):
            run.restore(run.Local(tmp_path),config)
