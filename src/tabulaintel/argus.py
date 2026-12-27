"""ARGUS: bounded, offline structured observation review and event export."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from .cli import canonical, parse_timestamp as _parse_timestamp, string
from .storage import open_database,migration_lock
from datetime import datetime

def parse_timestamp(value):
    return datetime.fromisoformat(_parse_timestamp(value)).isoformat(timespec="microseconds")

TYPES = {"suspicious-message-reported", "policy-review-required", "confirmed-training-exercise", "account-review-required", "defensive-control-observation", "report-correction"}
SEVERITIES = {"info","low","medium","high"}
GRADES = {"verified","corroborated","unverified"}
ID = re.compile(r"[A-Z][A-Z0-9_-]{0,63}\Z")
def opaque(value):
    if not isinstance(value,str) or not ID.fullmatch(value): raise ValueError("opaque ID expected")
    return value

def digest(x):
    return hashlib.sha256(canonical(x).encode()).hexdigest()

def db_open(path):
    db=open_database(path)
    with db:
        migration_lock(db,1495031101)
        db.execute("CREATE TABLE IF NOT EXISTS argus_observation (id TEXT PRIMARY KEY,payload TEXT NOT NULL,source_blob TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS argus_receipt (id TEXT,source_blob TEXT,PRIMARY KEY(id,source_blob))")
        db.execute("CREATE TABLE IF NOT EXISTS argus_review (id TEXT,at TEXT,status TEXT,reviewer TEXT,rationale TEXT,PRIMARY KEY(id,at))")
    return db

def read_report(path):
    with Path(path).open("rb") as f: raw=f.read(1024*1024+1)
    if len(raw)>1024*1024: raise ValueError("report too large")
    def pairs(items):
        out={}
        for k,v in items:
            if k in out: raise ValueError("duplicate key")
            out[k]=v
        return out
    x=json.loads(raw.decode("utf-8"),object_pairs_hook=pairs)
    if not isinstance(x,dict) or set(x)!={"schema","campaign_id","report_id","source_label","source_grade","observations"} or x["schema"]!="argus-observations/1": raise ValueError("bad report schema")
    campaign=opaque(x["campaign_id"]); report=opaque(x["report_id"]); source=string(x["source_label"],160)
    if x["source_grade"] not in GRADES: raise ValueError("bad source grade")
    if not isinstance(x["observations"],list) or not 1<=len(x["observations"])<=500: raise ValueError("bad observation count")
    rows=[]
    for o in x["observations"]:
        if not isinstance(o,dict) or set(o)!={"observed_at","expires_at","event_type","severity","confidence","note"}: raise ValueError("bad observation schema")
        if o["event_type"] not in TYPES or o["severity"] not in SEVERITIES: raise ValueError("unknown observation category")
        if type(o["confidence"]) is not int or not 0<=o["confidence"]<=100: raise ValueError("bad confidence")
        at=parse_timestamp(o["observed_at"]); exp=parse_timestamp(o["expires_at"])
        if exp<=at: raise ValueError("expiry must follow observation")
        rows.append(dict(campaign_id=campaign,report_id=report,source_label=source,source_grade=x["source_grade"],observed_at=at,expires_at=exp,event_type=o["event_type"],severity=o["severity"],confidence=o["confidence"],note=string(o["note"],800)))
    return hashlib.sha256(raw).hexdigest(), rows

def import_report(db,path):
    blob,rows=read_report(path); added=0
    with db:
        for row in rows:
            ident=digest(row)
            added+=db.execute("INSERT INTO argus_observation VALUES (?,?,?) ON CONFLICT DO NOTHING",(ident,canonical(row),blob)).rowcount
            db.execute("INSERT INTO argus_receipt VALUES (?,?) ON CONFLICT DO NOTHING",(ident,blob))
    return {"added":added,"duplicates":len(rows)-added,"source_sha256":blob}

def record_review(db, ident, at, status, reviewer, rationale):
    at=parse_timestamp(at)
    if status not in {"accepted","rejected","pending"}: raise ValueError("bad status")
    row=db.execute("SELECT payload FROM argus_observation WHERE id=?",(ident,)).fetchone()
    if not row: raise ValueError("unknown observation")
    if at<json.loads(row["payload"])["observed_at"]: raise ValueError("review precedes observation")
    with db: db.execute("INSERT INTO argus_review VALUES (?,?,?,?,?)",(ident,at,status,string(reviewer,100),string(rationale,500)))

def timeline(db,campaign,as_of):
    opaque(campaign); as_of=parse_timestamp(as_of); rows=[]
    for r in db.execute("SELECT * FROM argus_observation"):
        o=json.loads(r["payload"])
        if o["campaign_id"]!=campaign or o["observed_at"]>as_of: continue
        review=db.execute("SELECT at,status,reviewer,rationale FROM argus_review WHERE id=? AND at<=? ORDER BY at DESC LIMIT 1",(r["id"],as_of)).fetchone()
        o.update(id=r["id"],source_blobs=[x["source_blob"] for x in db.execute("SELECT source_blob FROM argus_receipt WHERE id=? ORDER BY source_blob",(r["id"],))],review=dict(review) if review else None,expired=o["expires_at"]<=as_of)
        rows.append(o)
    return sorted(rows,key=lambda o:(o["observed_at"],o["id"]))

def events(db,campaign,as_of):
    return [{"schema_version":"1","source":"argus-intelligence","event_id":"argus-"+o["id"],"observed_at":o["observed_at"],"event_type":o["event_type"],"severity":o["severity"],"summary":"Reviewed defensive observation: "+o["event_type"].replace("-"," "),"evidence_refs":["argus-evidence-"+o["id"]]} for o in timeline(db,campaign,as_of) if o["review"] and o["review"]["status"]=="accepted" and not o["expired"]]

def brief(db,campaign,as_of):
    rows=timeline(db,campaign,as_of)
    accepted=[o for o in rows if o["review"] and o["review"]["status"]=="accepted" and not o["expired"]]
    lines=[f"ARGUS — Defensive Intelligence Brief | {campaign}",f"Observation and review cutoff: {parse_timestamp(as_of)}",f"Reviewed, unexpired observations: {len(accepted)} / {len(rows)}",""]
    for o in accepted:
        lines.extend([f"- {o['observed_at']} | {o['severity']} | {o['event_type']}",f"  Source: {o['source_label']} ({o['source_grade']}); analyst confidence {o['confidence']}/100",f"  Note: {o['note']}",f"  Review: {o['review']['rationale']}",f"  Evidence ID: {o['id']}"])
    lines.extend(["","Limitations: source grade, confidence, review identity and expiry are analyst supplied. This is a local review of supplied records, not live threat telemetry or independent attribution."])
    return "\n".join(lines)

def main(argv=None):
    p=argparse.ArgumentParser(description="ARGUS local analyst workflow");p.add_argument("--db",required=True)
    s=p.add_subparsers(dest="command",required=True);i=s.add_parser("ingest");i.add_argument("report")
    r=s.add_parser("review");r.add_argument("id");r.add_argument("status",choices=["accepted","rejected","pending"]);r.add_argument("--at",required=True);r.add_argument("--reviewer",required=True);r.add_argument("--rationale",required=True)
    for name in ("timeline","events","brief"):
        q=s.add_parser(name);q.add_argument("campaign");q.add_argument("--as-of",required=True)
    a=p.parse_args(argv)
    try:
        with db_open(a.db) as db:
            if a.command=="ingest": print(json.dumps(import_report(db,a.report),indent=2))
            elif a.command=="review": record_review(db,a.id,a.at,a.status,a.reviewer,a.rationale);print("Review recorded.")
            elif a.command=="brief": print(brief(db,a.campaign,a.as_of))
            else: print(json.dumps((timeline if a.command=="timeline" else events)(db,a.campaign,a.as_of),indent=2))
    except (ValueError,TypeError,sqlite3.Error,OSError,RecursionError): print("Invalid input or local database operation failed.",file=sys.stderr);return 2
    return 0
if __name__=="__main__": raise SystemExit(main())
