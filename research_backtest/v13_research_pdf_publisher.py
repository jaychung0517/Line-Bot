"""Render an auditable Traditional Chinese V1.3 PDF from one completed research summary.

Offline only. No market-data HTTP, secrets, raw FinMind daily price or trade list.
Input schema: title, run_id, report_date, findings, methods, risks, next_actions,
and source_sha256. Historical dynamic-R/PIT limitations must be explicitly tagged.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

REPORT_SCHEMA="TW_VOLUME_V13_ONE_ROUND_RESEARCH_PDF_V1"
ALLOWED_STATUSES={"EXPLORATORY_ONLY","PIT_VERIFIED_FORMAL","SOURCE_QA_ONLY"}


def load_report(manifest:Path)->dict:
    d=json.loads(manifest.read_text(encoding="utf-8"))
    if d.get("schema")!=REPORT_SCHEMA:
        raise ValueError("V1.3 PDF report manifest schema invalid")
    for key in ("title","run_id","report_date","study_status"):
        if not isinstance(d.get(key),str) or not d[key].strip():
            raise ValueError("Missing required research identity: "+key)
    if d["study_status"] not in ALLOWED_STATUSES:
        raise ValueError("Unrecognized research evidence status")
    if d["study_status"]=="PIT_VERIFIED_FORMAL" and not all(
        d.get(key) is True for key in
        ("issuer_pit_verified","corporate_entitlements_verified",
         "actual_execution_model_verified","volume_source_contract_verified")
    ):
        raise ValueError("Formal report cannot claim status without all evidence gates")
    for key in ("findings","methods","risks","next_actions"):
        if not isinstance(d.get(key),list) or not d[key] or any(
            not isinstance(x,str) or not x.strip() or len(x)>1000
            for x in d[key]):
            raise ValueError("Required non-empty report section: "+key)
    if not isinstance(d.get("source_sha256"),dict) or not d["source_sha256"]:
        raise ValueError("Source provenance SHA manifest required")
    for name,value in d["source_sha256"].items():
        if (not isinstance(name,str) or len(name)>140 or
            not isinstance(value,str) or len(value)!=64 or
            any(ch not in "0123456789abcdef" for ch in value)):
            raise ValueError("Source checksum invalid")
    if any(name in d for name in ("raw_ohlcv","api_token","secrets","account_password")):
        raise ValueError("Private source or credential fields forbidden in research PDF")
    return d


def make_pdf(manifest:Path,out:Path)->dict:
    d=load_report(manifest)
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
    from xml.sax.saxutils import escape
    # Uniform high-contrast text: titles, section headers, body and source URLs.
    pdfmetrics.registerFont(UnicodeCIDFont("MSung-Light"))
    title=ParagraphStyle("Title",fontName="MSung-Light",fontSize=17,leading=25,
                         spaceAfter=12,textColor=colors.black)
    heading=ParagraphStyle("Head",fontName="MSung-Light",fontSize=12,leading=18,
                           spaceBefore=10,spaceAfter=6,
                           textColor=colors.black)
    body=ParagraphStyle("Body",fontName="MSung-Light",fontSize=9.6,leading=15,
                        spaceAfter=7,textColor=colors.black)
    small=ParagraphStyle("Small",fontName="MSung-Light",fontSize=8.8,leading=13,textColor=colors.black)
    doc=SimpleDocTemplate(str(out),pagesize=A4,
                          leftMargin=17*mm,rightMargin=17*mm,
                          topMargin=19*mm,bottomMargin=18*mm,
                          title=d["title"])
    s=[Paragraph(escape(d["title"]),title),
       Paragraph("研究日期："+escape(d["report_date"])+"　Run："+escape(d["run_id"])+"　性質："+escape(d["study_status"]),small),
       Spacer(1,6)]
    for key,header in (
        ("methods","研究方法與資料區段"),
        ("findings","本輪結果與期望 R"),
        ("risks","限制、右設限、風控與統計風險"),
        ("next_actions","下一步"),
    ):
        s.append(Paragraph(header,heading))
        for item in d[key]:
            s.append(Paragraph("• "+escape(item),body))
    s.append(Paragraph("來源檔 SHA256（研究可重現性）",heading))
    for source,sha in sorted(d["source_sha256"].items()):
        s.append(Paragraph(escape(source)+": "+escape(sha),small))
    s.append(Spacer(1,14))
    s.append(Paragraph(
        "注意：來源缺漏、存活者偏差、公司行動與真實成交若未通過驗證，不能把探索期望 R 當作可投資策略報酬。",
        body))
    out.parent.mkdir(parents=True,exist_ok=True)
    doc.build(s)
    digest=hashlib.sha256(out.read_bytes()).hexdigest()
    return {"status":"rendered","path":str(out),"bytes":out.stat().st_size,
            "sha256":digest,"source_manifest_sha256":
               hashlib.sha256(manifest.read_bytes()).hexdigest(),
            "upload_to_drive_verified":False}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--manifest",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    print(json.dumps(make_pdf(a.manifest,a.out),ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
