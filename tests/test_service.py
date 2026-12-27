import tempfile, unittest, io, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tabulaintel.service import connection,create_user,application
class ServiceTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=str(Path(self.tmp.name)/"test.sqlite")
  db=connection(self.path);create_user(db,"reviewer","correct-password","analyst");create_user(db,"reader","correct-password","viewer");db.close()
  self.app=application(self.path)
 def tearDown(self):self.tmp.cleanup()
 def req(self,method,path,data=None,token="",query=""):
  raw=b"" if data is None else json.dumps(data).encode()
  e={"REQUEST_METHOD":method,"PATH_INFO":path,"QUERY_STRING":query,"CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw),"HTTP_AUTHORIZATION":"Bearer "+token if token else ""}
  state=[]
  response=b"".join(self.app(e,lambda status,headers:state.append((status,dict(headers)))))
  return int(state[0][0].split()[0]),json.loads(response)
 def auth(self,name="reviewer"):
  s,v=self.req("POST","/api/login",{"username":name,"password":"correct-password"});self.assertEqual(s,200);return v["token"]
 def test_health_and_unauthorized(self):
  self.assertEqual(self.req("GET","/health")[0],200)
  self.assertEqual(self.req("GET","/api/campaigns")[0],401)
 def test_viewer_denied(self):
  t=self.auth("reader");self.assertEqual(self.req("POST","/api/ingest",{},t)[0],403)
 def test_session_and_logout(self):
  t=self.auth();self.assertEqual(self.req("GET","/api/campaigns",token=t)[0],200)
  self.assertEqual(self.req("POST","/api/logout",{},t)[0],200)
  self.assertEqual(self.req("GET","/api/campaigns",token=t)[0],401)
 def test_persistence_and_review_identity(self):
  t=self.auth()
  report=json.loads((Path(__file__).resolve().parents[1]/"examples"/"argus-report.json").read_text())
  upcoming=datetime.now(timezone.utc)+timedelta(days=10)
  for x in report["observations"]:x["expires_at"]=upcoming.isoformat()
  self.assertEqual(self.req("POST","/api/ingest",report,t)[1]["added"],2)
  self.app=application(self.path)
  from urllib.parse import urlencode
  q=urlencode({"campaign":"TRAINING-01","as_of":(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()})
  s,rows=self.req("GET","/api/timeline",token=t,query=q);self.assertEqual(s,200);self.assertEqual(len(rows),2)
  self.assertEqual(self.req("POST","/api/review",{"id":rows[0]["id"],"status":"accepted","rationale":"Synthetic case"},t)[1]["reviewer"],"reviewer")
  # Latest state survives reopening, reviewer derives from authenticated actor.
  self.app=application(self.path);s,rows=self.req("GET","/api/timeline",token=t,query=q)
  self.assertEqual(rows[0]["review"]["reviewer"],"reviewer")
  self.assertEqual(len(self.req("GET","/api/events",token=t,query=q)[1]),1)
 def test_reject_forged_review_actor(self):
  self.assertEqual(self.req("POST","/api/review",{"id":"x","status":"accepted","rationale":"x","reviewer":"other"},self.auth())[0],400)
 def test_invalid_password(self):
  self.assertEqual(self.req("POST","/api/login",{"username":"reviewer","password":"wrong"})[0],401)

 def test_expired_session(self):
  t=self.auth();db=connection(self.path)
  with db:db.execute("UPDATE argus_sessions SET expires=0")
  db.close()
  self.assertEqual(self.req("GET","/api/campaigns",token=t)[0],401)
 def test_migrate_existing_argus(self):
  from tabulaintel.argus import db_open,import_report
  old=str(Path(self.tmp.name)/"legacy.sqlite")
  db=db_open(old);import_report(db,Path(__file__).resolve().parents[1]/"examples"/"argus-report.json");db.close()
  db=connection(old);self.assertEqual(db.execute("SELECT count(*) FROM argus_observation").fetchone()[0],2);db.close()
 def test_authenticated_publisher_cache_and_roles(self):
  calls=[]
  def mock():calls.append(1);return "2026-12-23T19:50:15+00:00"
  self.app=application(self.path,publisher_fetcher=mock)
  self.assertEqual(self.req("GET","/api/publisher")[0],401)
  viewer=self.auth("reader")
  self.assertEqual(self.req("POST","/api/publisher/refresh",{},viewer)[0],403)
  t=self.auth()
  self.assertEqual(self.req("POST","/api/publisher/refresh",{"url":"anything"},t)[0],400)
  self.assertEqual(self.req("POST","/api/publisher/refresh",{},t)[0],200)
  self.assertEqual(self.req("GET","/api/publisher",token=viewer)[1]["mirror_pushed_at"],"2026-12-23T19:50:15+00:00")
  self.req("POST","/api/publisher/refresh",{},t);self.assertEqual(len(calls),1)

 def test_one_time_bootstrap_no_reset(self):
  from tabulaintel.service import bootstrap_owner,login
  import secrets
  path=str(Path(self.tmp.name)/"bootstrap.sqlite")
  db=connection(path);password=secrets.token_urlsafe(32)
  self.assertTrue(bootstrap_owner(db,"initial-owner",password))
  self.assertFalse(bootstrap_owner(db,"other-owner",secrets.token_urlsafe(32)))
  self.assertFalse(bootstrap_owner(db,"initial-owner",secrets.token_urlsafe(32)))
  self.assertEqual(login(db,"initial-owner",password)["role"],"admin");db.close()
 def test_bootstrap_reject_short_secret(self):
  from tabulaintel.service import bootstrap_owner
  db=connection(str(Path(self.tmp.name)/"badbootstrap.sqlite"))
  with self.assertRaises(ValueError):bootstrap_owner(db,"owner","short")
  self.assertEqual(db.execute("SELECT count(*) FROM argus_users").fetchone()[0],0);db.close()

 def test_catalog_aggregate_api_and_roles(self):
  from test_catalog_metrics import aggregate
  calls=[]
  def mock():calls.append(1);return aggregate()
  self.app=application(self.path,catalog_fetcher=mock)
  self.assertEqual(self.req("GET","/api/catalog")[0],401)
  viewer=self.auth("reader")
  self.assertEqual(self.req("POST","/api/catalog/refresh",{},viewer)[0],403)
  t=self.auth()
  self.assertEqual(self.req("POST","/api/catalog/refresh",{"url":"anything"},t)[0],400)
  self.assertEqual(self.req("POST","/api/catalog/refresh",{},t,query="url=anything")[0],400)
  self.assertEqual(self.req("POST","/api/catalog/refresh",{},t)[1]["metrics"],aggregate())
  self.app=application(self.path,catalog_fetcher=mock)
  self.assertEqual(self.req("GET","/api/catalog",token=viewer)[1]["metrics"],aggregate())
  self.req("POST","/api/catalog/refresh",{},t);self.assertEqual(len(calls),1)
