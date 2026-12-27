"""Local case analysis with explicit provenance and review."""
import argparse
import hashlib
import html
import json
from pathlib import Path
import sqlite3
from datetime import datetime
import sys

def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)

def digest(obj):
    return hashlib.sha256(canonical(obj).encode("ascii")).hexdigest()

def parse_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    dt = datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.utcoffset() is None:
        raise ValueError("timestamp requires offset")
    from datetime import timezone
    return dt.astimezone(timezone.utc).isoformat()

def string(value, max_len=1000):
    if not isinstance(value,str) or not value.strip() or len(value)>max_len:
        raise ValueError("invalid text")
    return value.strip()

def connect(file):
    db=sqlite3.connect(file)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY,title TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS evidence (case_id TEXT REFERENCES cases(id), digest TEXT, timestamp TEXT, source TEXT, source_grade TEXT, confidence INTEGER, subject TEXT, observation TEXT, review TEXT DEFAULT 'pending', reviewer TEXT, rationale TEXT, PRIMARY KEY(case_id,digest))")
    return db

def ingest(db, path):
    with Path(path).open("rb") as f:
        raw=f.read(2*1024*1024+1)
    if len(raw)>2*1024*1024:
        raise ValueError("input exceeds 2 MiB")
    def pairs(items):
        out={}
        for k,v in items:
            if k in out: raise ValueError("duplicate JSON key")
            out[k]=v
        return out
    x=json.loads(raw.decode("utf-8"),object_pairs_hook=pairs)
    if not isinstance(x,dict) or set(x)!={"case_id","title","records"}: raise ValueError("invalid case object")
    case=string(x["case_id"],100); title=string(x["title"],200)
    if not isinstance(x["records"],list) or len(x["records"])>1000: raise ValueError("invalid records")
    records=[]
    for r in x["records"]:
        if not isinstance(r,dict) or set(r)!={"timestamp","source","source_grade","confidence","subject","observation"}: raise ValueError("invalid record")
        grade=r["source_grade"]
        if grade not in ("verified","corroborated","unverified"): raise ValueError("invalid grade")
        if type(r["confidence"]) is not int or not 0<=r["confidence"]<=100: raise ValueError("invalid confidence")
        clean=dict(timestamp=parse_timestamp(r["timestamp"]),source=string(r["source"],200),source_grade=grade,confidence=r["confidence"],subject=string(r["subject"],200),observation=string(r["observation"]))
        records.append((case,digest(clean),*clean.values()))
    with db:
        db.execute("INSERT OR IGNORE INTO cases VALUES (?,?)",(case,title))
        old=db.execute("SELECT title FROM cases WHERE id=?",(case,)).fetchone()
        if old["title"]!=title: raise ValueError("case title mismatch")
        added=0
        for r in records:
            added+=db.execute("INSERT OR IGNORE INTO evidence(case_id,digest,timestamp,source,source_grade,confidence,subject,observation) VALUES (?,?,?,?,?,?,?,?)",r).rowcount
    return {"case":case,"added":added,"duplicates":len(records)-added,"input_sha256":hashlib.sha256(raw).hexdigest()}

def review(db,case,record,status,reviewer,rationale):
    if status not in ("accepted","rejected","pending"): raise ValueError("invalid status")
    with db:
        n=db.execute("UPDATE evidence SET review=?,reviewer=?,rationale=? WHERE case_id=? AND digest=?",(status,string(reviewer,100),string(rationale),case,record)).rowcount
        if not n: raise ValueError("record not found")

def report(db,case):
    row=db.execute("SELECT * FROM cases WHERE id=?",(case,)).fetchone()
    if not row: raise ValueError("unknown case")
    evidence=[dict(r) for r in db.execute("SELECT * FROM evidence WHERE case_id=? ORDER BY timestamp,digest",(case,))]
    return {"schema":"tabula-intelligence-case/1","case":dict(row),"evidence":evidence,
            "counts":{s:sum(r["review"]==s for r in evidence) for s in ("pending","accepted","rejected")},
            "limitations":"Confidence and source grade are supplied by analysts, not independent probabilities. Review records are not signed or immutable. No live collection or attribution."}

def dashboard(r):
    e=lambda x:html.escape(str(x))
    title=e(r["case"]["title"])
    counts="".join(f'<div class="tile"><b>{e(v)}</b><span>{e(k.title())}</span></div>' for k,v in r["counts"].items())
    rows="".join("<tr>"+"".join(f"<td>{e(v)}</td>" for v in (x["timestamp"],x["subject"],x["observation"],x["source"],x["source_grade"],x["confidence"],x["review"],x["reviewer"] or "—",x["rationale"] or "—",x["digest"]))+"</tr>" for x in r["evidence"])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} | TabulaIntel</title><style>
    body{{margin:0;font:16px system-ui;background:#101a25;color:#e6edf3}} main{{max-width:1200px;margin:auto;padding:2rem}} h1{{font-size:2rem}} .tag{{color:#a7d7e1;text-transform:uppercase;letter-spacing:.18em;font-size:12px}} .tiles{{display:flex;gap:1rem;flex-wrap:wrap}} .tile{{padding:1.2rem;min-width:120px;background:#223548;border-radius:8px}} .tile b{{font-size:2rem;display:block}} .tile span{{color:#c4d5e5}} .scroll{{overflow:auto}} table{{border-collapse:collapse;background:#162536;font-size:14px;width:100%}} th,td{{padding:12px;border-bottom:1px solid #3b4d60;text-align:left;vertical-align:top}} td:last-child{{overflow-wrap:anywhere;min-width:140px}} th{{color:#a7d7e1;background:#223548}} aside{{margin:2rem 0;color:#d2dee9;line-height:1.5}} code{{overflow-wrap:anywhere}}</style><main><p class="tag">TabulaIntel • Local case review</p><h1>{title}</h1><p>Case <code>{e(r["case"]["id"])}</code> • observation timeline</p><div class="tiles">{counts}</div><aside>{e(r["limitations"])} Review the source and rationale before relying on any observation.</aside><h2>Chronological evidence register</h2><div class="scroll"><table><caption>Evidence and analyst decisions</caption><thead><tr>{"".join(f'<th scope="col">{h}</th>' for h in ["UTC timestamp","Subject","Observation","Source","Grade","Confidence","Review","Reviewer","Rationale","Record digest"])}</tr></thead><tbody>{rows}</tbody></table></div></main></html>"""

def brief(r):
    lines=[r["case"]["title"],"INTELLIGENCE BRIEF — ANALYST REVIEW",f"Case: {r['case']['id']}",f"Accepted observations: {r['counts']['accepted']} | Pending: {r['counts']['pending']} | Rejected: {r['counts']['rejected']}","", "Reviewed observations:"]
    for x in r["evidence"]:
        if x["review"]=="accepted":
            lines.extend([f"- {x['timestamp']} — {x['subject']}: {x['observation']}",f"  Source: {x['source']} ({x['source_grade']}); analyst confidence {x['confidence']}/100",f"  Review rationale: {x['rationale']}; evidence digest: {x['digest']}"])
    lines.extend(["","Limitations: "+r["limitations"],"Pending/rejected observations are excluded from the reviewed findings; consult the separate evidence register."])
    return "\n".join(lines)+"\n"

def main(argv=None):
    p=argparse.ArgumentParser(description="Offline threat intelligence case review; local authorized inputs only")
    p.add_argument("--db",required=True)
    subs=p.add_subparsers(dest="command",required=True)
    i=subs.add_parser("ingest");i.add_argument("input")
    v=subs.add_parser("review");v.add_argument("case");v.add_argument("digest");v.add_argument("status",choices=["pending","accepted","rejected"]);v.add_argument("--reviewer",required=True);v.add_argument("--rationale",required=True)
    o=subs.add_parser("export");o.add_argument("case");o.add_argument("--format",choices=["json","html","brief"],default="json")
    a=p.parse_args(argv)
    try:
        with connect(a.db) as db:
            if a.command=="ingest": print(json.dumps(ingest(db,a.input),indent=2))
            elif a.command=="review": review(db,a.case,a.digest,a.status,a.reviewer,a.rationale);print("Review saved.")
            else:
                r=report(db,a.case)
                print({"json":lambda:json.dumps(r,indent=2),"html":lambda:dashboard(r),"brief":lambda:brief(r)}[a.format]())
    except (ValueError,TypeError,OSError,sqlite3.Error,RecursionError) as ex:
        print("Invalid input or local database operation failed.",file=sys.stderr);return 2
    return 0
if __name__=="__main__": raise SystemExit(main())
