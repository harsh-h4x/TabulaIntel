"""Single-workspace durable ARGUS service with explicit local accounts."""
from __future__ import annotations
import argparse, getpass, hashlib, hmac, json, secrets, sqlite3, tempfile, time, os, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server, WSGIRequestHandler
from .argus import db_open, import_report, record_review, timeline, events, brief
from .publisher import migrate as migrate_publisher,status as publisher_status,refresh as publisher_refresh,fetch_metadata
from .storage import migration_lock
from .catalog_metrics import migrate as migrate_catalog, status as catalog_status, refresh as catalog_refresh, fetch_metrics

ROLES={"admin","analyst","viewer"}
ITERATIONS=600_000
MAX_BODY=1024*1024
MAX_SESSIONS=12
SESSION_TTL=8*3600

def connection(path):
    db=db_open(path)
    if not getattr(db,"postgres",False):db.execute("PRAGMA busy_timeout=5000")
    with db:
        migration_lock(db,1495031102)
        db.execute("CREATE TABLE IF NOT EXISTS argus_service_meta (name TEXT PRIMARY KEY,value TEXT NOT NULL)")
        version=db.execute("SELECT value FROM argus_service_meta WHERE name='schema_version'").fetchone()
        if version and version['value']!='1': raise RuntimeError("Unsupported service schema")
        db.execute("CREATE TABLE IF NOT EXISTS argus_users (username TEXT PRIMARY KEY,salt TEXT NOT NULL,verifier TEXT NOT NULL,role TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS argus_sessions (token_hash TEXT PRIMARY KEY,username TEXT NOT NULL,expires BIGINT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS argus_login_limits (username TEXT PRIMARY KEY,attempts INTEGER NOT NULL,until BIGINT NOT NULL)")
        db.execute("INSERT INTO argus_service_meta VALUES ('schema_version','1') ON CONFLICT DO NOTHING")
        migrate_publisher(db)
        migrate_catalog(db)
    return db

def user_id(value):
    if not isinstance(value,str) or not 1<=len(value)<=64 or not value.isascii() or not all(c.isalnum() or c in "-_." for c in value):
        raise ValueError("invalid username")
    return value.lower()

def password_hash(pw,salt):
    return hashlib.pbkdf2_hmac("sha256",pw.encode(),bytes.fromhex(salt),ITERATIONS).hex()

def create_user(db,name,pw,role):
    name=user_id(name)
    if role not in ROLES or not isinstance(pw,str) or not 12<=len(pw)<=256:raise ValueError("invalid password or role")
    salt=secrets.token_hex(16);verifier=password_hash(pw,salt)
    with db:
        if getattr(db,"postgres",False):migration_lock(db,1495031103)
        else:db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO argus_users VALUES (?,?,?,?)",(name,salt,verifier,role))

def bootstrap_owner(db,name,pw):
    """Create the initial admin only while the account table is empty."""
    name=user_id(name)
    if not isinstance(pw,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43,128}",pw):
        raise ValueError("Bootstrap needs a randomly generated URL-safe secret")
    salt=secrets.token_hex(16);verifier=password_hash(pw,salt)
    with db:
        if getattr(db,"postgres",False):migration_lock(db,1495031103)
        else:db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM argus_users LIMIT 1").fetchone():return False
        db.execute("INSERT INTO argus_users VALUES (?,?,?,?)",(name,salt,verifier,"admin"))
    return True


def digest(token):return hashlib.sha256(token.encode()).hexdigest()

def login(db,user,pw):
    try:name=user_id(user)
    except ValueError: name="invalid"
    if not isinstance(pw,str) or len(pw)>256:return None
    now=int(time.time());limit=db.execute("SELECT attempts,until FROM argus_login_limits WHERE username=?",(name,)).fetchone()
    if limit and limit["until"]>now and limit["attempts"]>=5:return None
    row=db.execute("SELECT * FROM argus_users WHERE username=?",(name,)).fetchone()
    salt=row["salt"] if row else "0"*32
    equal=hmac.compare_digest(password_hash(pw,salt),row["verifier"] if row else "0"*64)
    if not equal or not row:
        if not row:return None
        with db:
            count=limit["attempts"]+1 if limit and limit["until"]>now else 1
            until=limit["until"] if limit and limit["until"]>now else now+300
            db.execute("INSERT INTO argus_login_limits VALUES (?,?,?) ON CONFLICT(username) DO UPDATE SET attempts=excluded.attempts,until=excluded.until",(name,count,until))
        return None
    token=secrets.token_urlsafe(32)
    with db:
        db.execute("DELETE FROM argus_login_limits WHERE username=?",(name,))
        db.execute("DELETE FROM argus_sessions WHERE expires<=?",(now,))
        recent=db.execute("SELECT token_hash FROM argus_sessions WHERE username=? ORDER BY expires DESC,token_hash",(name,)).fetchall()
        for old in recent[MAX_SESSIONS-1:]:db.execute("DELETE FROM argus_sessions WHERE token_hash=?",(old["token_hash"],))
        db.execute("INSERT INTO argus_sessions VALUES (?,?,?)",(digest(token),name,now+SESSION_TTL))
    return {"token":token,"username":name,"role":row["role"],"expires_in":SESSION_TTL}

def auth(db,env):
    header=env.get("HTTP_AUTHORIZATION","")
    if not header.startswith("Bearer ") or len(header)>256:return None
    token=header[7:]
    return db.execute("SELECT u.username,u.role,s.token_hash FROM argus_users u JOIN argus_sessions s ON s.username=u.username WHERE s.token_hash=? AND s.expires>?",(digest(token),int(time.time()))).fetchone()

def now():return datetime.now(timezone.utc).isoformat(timespec="microseconds")

def response(start,status,obj,ctype="application/json; charset=utf-8"):
    body=json.dumps(obj,ensure_ascii=True).encode() if ctype.startswith("application/json") else obj
    start(status,[("Content-Type",ctype),("Content-Length",str(len(body))),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; connect-src 'self'")])
    return [body]

def body_json(env):
    if env.get("CONTENT_TYPE","").split(";")[0]!="application/json":raise ValueError("JSON required")
    n=int(env.get("CONTENT_LENGTH","0"))
    if not 0<n<=MAX_BODY:raise ValueError("body rejected")
    raw=env["wsgi.input"].read(n)
    if len(raw)!=n:raise ValueError("truncated body")
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError("duplicate key")
            d[k]=v
        return d
    obj=json.loads(raw.decode(),object_pairs_hook=pairs)
    if not isinstance(obj,dict):raise ValueError("object required")
    return obj,raw

def application(path, publisher_fetcher=fetch_metadata, bootstrap=None, catalog_fetcher=fetch_metrics):
    # Fail fast if database cannot be opened or migrated.
    db=connection(path)
    try:
        if bootstrap is not None:bootstrap_owner(db,*bootstrap)
    finally:db.close()
    def app(env,start):
        route=env.get("PATH_INFO","");method=env.get("REQUEST_METHOD","GET")
        if method=="GET" and route in {"/","/service.js","/service.css"}:
            name={"/":"service.html","/service.js":"service.js","/service.css":"service.css"}[route]
            mime={"/":"text/html; charset=utf-8","/service.js":"text/javascript; charset=utf-8","/service.css":"text/css; charset=utf-8"}[route]
            return response(start,"200 OK",Path(__file__).with_name(name).read_bytes(),mime)
        if method=="GET" and route=="/health":return response(start,"200 OK",{"status":"ok","schema_version":"1"})
        db=None
        try:
            db=connection(path)
            if method=="POST" and route=="/api/login":
                x,_=body_json(env)
                if set(x)!={"username","password"}:raise ValueError("invalid login")
                out=login(db,x["username"],x["password"])
                return response(start,"200 OK" if out else "401 Unauthorized",out or {"error":"Login rejected"})
            actor=auth(db,env)
            if not actor:return response(start,"401 Unauthorized",{"error":"Authentication required"})
            if method=="POST" and route=="/api/logout":
                with db:db.execute("DELETE FROM argus_sessions WHERE token_hash=?",(actor["token_hash"],))
                return response(start,"200 OK",{"status":"signed_out"})
            if method=="GET" and route=="/api/publisher":return response(start,"200 OK",publisher_status(db))
            if method=="POST" and route=="/api/publisher/refresh":
                if actor["role"] not in {"admin","analyst"}:return response(start,"403 Forbidden",{"error":"Write permission required"})
                x,_=body_json(env)
                if x:raise ValueError("No refresh parameters allowed")
                return response(start,"200 OK",publisher_refresh(db,publisher_fetcher))
            if method=="GET" and route=="/api/catalog":return response(start,"200 OK",catalog_status(db))
            if method=="POST" and route=="/api/catalog/refresh":
                if actor["role"] not in {"admin","analyst"}:return response(start,"403 Forbidden",{"error":"Write permission required"})
                x,_=body_json(env)
                if x or env.get("QUERY_STRING"):raise ValueError("No refresh parameters allowed")
                return response(start,"200 OK",catalog_refresh(db,catalog_fetcher))
            if method=="GET" and route=="/api/campaigns":
                ids=sorted({json.loads(r["payload"])["campaign_id"] for r in db.execute("SELECT payload FROM argus_observation")})
                return response(start,"200 OK",{"campaigns":ids})
            if method=="POST" and route in {"/api/ingest","/api/review"}:
                if actor["role"] not in {"admin","analyst"}:return response(start,"403 Forbidden",{"error":"Write permission required"})
                x,raw=body_json(env)
                if route=="/api/ingest":
                    with tempfile.TemporaryDirectory() as temp:
                        target=Path(temp)/"report.json";target.write_bytes(raw)
                        out=import_report(db,target)
                    return response(start,"200 OK",out)
                if set(x)!={"id","status","rationale"}:raise ValueError("invalid review")
                record_review(db,x["id"],now(),x["status"],actor["username"],x["rationale"])
                return response(start,"200 OK",{"status":"reviewed","reviewer":actor["username"]})
            if method=="GET" and route in {"/api/timeline","/api/events","/api/brief"}:
                q=parse_qs(env.get("QUERY_STRING",""),max_num_fields=4)
                if set(q)!={"campaign","as_of"} or any(len(v)!=1 for v in q.values()):raise ValueError("invalid query")
                which={"/api/timeline":timeline,"/api/events":events,"/api/brief":brief}[route]
                value=which(db,q["campaign"][0],q["as_of"][0])
                return response(start,"200 OK",value)
            return response(start,"404 Not Found",{"error":"Unknown route"})
        except (ValueError,TypeError,UnicodeError,RecursionError,sqlite3.IntegrityError):
            return response(start,"400 Bad Request",{"error":"Invalid input or conflicting record"})
        except sqlite3.Error:return response(start,"503 Service Unavailable",{"error":"Database unavailable"})
        finally:
            if db is not None:db.close()
    return app

class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass

def main(argv=None):
    os.umask(0o077)
    p=argparse.ArgumentParser(description="ARGUS authenticated single-workspace service")
    p.add_argument("--db",default=os.getenv("DATABASE_URL"))
    sub=p.add_subparsers(dest="command",required=True)
    u=sub.add_parser("create-user");u.add_argument("username");u.add_argument("--role",required=True,choices=sorted(ROLES))
    s=sub.add_parser("serve");s.add_argument("--host",default="127.0.0.1");s.add_argument("--port",default=8080,type=int)
    a=p.parse_args(argv)
    if not a.db:p.error("Use --db for a local path or configure DATABASE_URL privately")
    if a.command=="create-user":
        pw=getpass.getpass("Password (12+ characters): ")
        if pw!=getpass.getpass("Confirm password: "):p.error("Password mismatch")
        db=connection(a.db)
        try:create_user(db,a.username,pw,a.role)
        finally:db.close()
        print("Account created.")
    else:
        with make_server(a.host,a.port,application(a.db),handler_class=QuietHandler) as server:server.serve_forever()
if __name__=="__main__":main()
