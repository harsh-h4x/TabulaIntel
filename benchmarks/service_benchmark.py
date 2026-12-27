"""Sequential, fictional WSGI evidence-review benchmark; no network or credentials."""
import argparse
from datetime import datetime, timedelta, timezone
import io
import json
import os
import platform
import secrets
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

from tabulaintel.service import application, connection, create_user

def sample_report(run, count):
    return {
        "schema": "argus-observations/1", "campaign_id": "LAB",
        "report_id": f"LAB-{run}", "source_label": "Fictional training records",
        "source_grade": "corroborated",
        "observations": [
            {"observed_at":"2020-01-01T00:00:00Z","expires_at":"2099-01-01T00:00:00Z",
             "event_type":"defensive-control-observation","severity":"low",
             "confidence":70,"note":f"Fictional review exercise {n}"}
            for n in range(count)
        ],
    }

def summary(values):
    ordered=sorted(values)
    p95=ordered[(95*len(ordered)+99)//100-1]
    return {"samples":len(values),"median_ms":round(statistics.median(values)*1000,3),
            "p95_ms":round(p95*1000,3),"max_ms":round(max(values)*1000,3)}

def run(count=100, repeats=5):
    if not 1<=count<=500 or not 1<=repeats<=10:
        raise ValueError("bounded benchmark")
    metrics={k:[] for k in ("login","ingest","duplicate","timeline","review","events","logout")}
    def no_fetch():
        raise AssertionError("Benchmark must not use publisher network")
    for trial in range(repeats):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/"local.sqlite")
            db=connection(path)
            pw=secrets.token_urlsafe(32)
            try:create_user(db,"bench",pw,"analyst")
            finally:db.close()
            app=application(path,publisher_fetcher=no_fetch)
            token=""
            def call(metric, method, route, payload=None, query=""):
                body=json.dumps(payload).encode() if payload is not None else b""
                env={"REQUEST_METHOD":method,"PATH_INFO":route,"QUERY_STRING":query,
                     "CONTENT_LENGTH":str(len(body)),"CONTENT_TYPE":"application/json",
                     "wsgi.input":io.BytesIO(body),"HTTP_AUTHORIZATION":"Bearer "+token}
                status=[]
                start=time.perf_counter()
                data=json.loads(b"".join(app(env,lambda s,h:status.append(s))))
                metrics[metric].append(time.perf_counter()-start)
                assert status==["200 OK"],(route,status)
                return data
            token=call("login","POST","/api/login",{"username":"bench","password":pw})["token"]
            report=sample_report(trial,count)
            assert call("ingest","POST","/api/ingest",report)["added"]==count
            duplicate=call("duplicate","POST","/api/ingest",report)
            assert duplicate["added"]==0 and duplicate["duplicates"]==count
            query=urlencode({"campaign":"LAB","as_of":(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()})
            rows=call("timeline","GET","/api/timeline",query=query)
            assert len(rows)==count
            for row in rows:
                review=call("review","POST","/api/review",{"id":row["id"],"status":"accepted","rationale":"Fictional benchmark exercise"})
                assert review["reviewer"]=="bench"
            out=call("events","GET","/api/events",query=query)
            assert len(out)==count
            assert len({row["event_id"] for row in out})==count
            call("logout","POST","/api/logout",{})
    return {"environment":{"python":platform.python_version(),"sqlite":sqlite3.sqlite_version,
                "platform":platform.platform(),"logical_cpu_count_reported":os.cpu_count()},
            "observations_per_fresh_database":count,"trials":repeats,
            "method":"Sequential synchronous in-process WSGI, JSON serialization included; no HTTP socket or network.",
            "measurements":{k:summary(v) for k,v in metrics.items()},
            "ingest_observations_per_second":round(count*repeats/sum(metrics["ingest"]),2),
            "review_observations_per_second":round(count*repeats/sum(metrics["review"]),2)}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count",type=int,default=100)
    parser.add_argument("--repeats",type=int,default=5)
    args=parser.parse_args()
    print(json.dumps(run(args.count,args.repeats),indent=2))
