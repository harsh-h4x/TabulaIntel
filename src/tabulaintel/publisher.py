"""Optional fixed publisher repository metadata, never advisory contents."""
from __future__ import annotations
import json
import sqlite3
import time
from datetime import datetime, timezone
from urllib.error import URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

ENDPOINT="https://api.github.com/repos/cisagov/kev-data"
PUBLISHER="CISA KEV mirror repository"
MAX_BYTES=131072
TTL=300

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def fetch_metadata():
    """Fetch only public repository metadata, not the catalog or advisories."""
    req=Request(ENDPOINT,headers={"User-Agent":"ARGUS-publisher-status/1","Accept":"application/vnd.github+json"},method="GET")
    with build_opener(NoRedirect()).open(req,timeout=8) as res:
        if res.status!=200:raise ValueError("Publisher unavailable")
        raw=res.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Publisher response too large")
    x=json.loads(raw)
    if not isinstance(x,dict) or str(x.get("full_name","")).lower()!="cisagov/kev-data":raise ValueError("Unexpected publisher")
    pushed=x.get("pushed_at")
    if not isinstance(pushed,str) or len(pushed)>40:raise ValueError("Invalid push timestamp")
    stamp=datetime.fromisoformat(pushed.replace("Z","+00:00"))
    if stamp.tzinfo is None:raise ValueError("Invalid push timestamp")
    return stamp.astimezone(timezone.utc).isoformat()

def migrate(db):
    db.execute("CREATE TABLE IF NOT EXISTS argus_publisher (id INTEGER PRIMARY KEY CHECK(id=1), mirror_pushed_at TEXT, checked_at BIGINT,last_success BIGINT,error TEXT,refresh_lease BIGINT)")

def status(db):
    row=db.execute("SELECT mirror_pushed_at,checked_at,last_success,error FROM argus_publisher WHERE id=1").fetchone()
    def iso(value):
        return datetime.fromtimestamp(value,timezone.utc).isoformat() if value is not None else None
    return {"publisher":PUBLISHER,"source_url":ENDPOINT,"mirror_pushed_at":row["mirror_pushed_at"] if row else None,
            "checked_at":iso(row["checked_at"]) if row else None,"last_success_at":iso(row["last_success"]) if row else None,
            "error":row["error"] if row else None,"fresh":bool(row and row["last_success"] is not None and time.time()-row["last_success"]<TTL and not row["error"]),
            "semantics":"Repository push timestamp only; not catalog release time, record count, advisory contents or threat telemetry."}

def refresh(db,fetcher=fetch_metadata):
    current=int(time.time())
    # Serialize only the refresh lease, never hold database lock over network.
    with db:
        db.execute("INSERT INTO argus_publisher(id) VALUES (1) ON CONFLICT DO NOTHING")
        changed=db.execute("UPDATE argus_publisher SET refresh_lease=? WHERE id=1 AND (refresh_lease IS NULL OR refresh_lease<=?) AND (checked_at IS NULL OR checked_at<=?)",(current+30,current,current-TTL)).rowcount
    if not changed:return status(db)
    try:
        value=fetcher()
        # Validate normalized timestamp even when test feeds are substituted.
        dt=datetime.fromisoformat(value)
        if dt.tzinfo is None:raise ValueError("Timestamp missing timezone")
        value=dt.astimezone(timezone.utc).isoformat()
        updated=int(time.time())
        with db:db.execute("UPDATE argus_publisher SET mirror_pushed_at=?,checked_at=?,last_success=?,error=NULL,refresh_lease=NULL WHERE id=1",(value,updated,updated))
    except (OSError,ValueError,URLError,TypeError,OverflowError):
        updated=int(time.time())
        with db:db.execute("UPDATE argus_publisher SET checked_at=?,error=?,refresh_lease=NULL WHERE id=1",(updated,"Publisher metadata unavailable or invalid"))
    return status(db)
