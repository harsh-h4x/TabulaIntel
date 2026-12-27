"""Actual PostgreSQL integration. Dedicated ephemeral CI database only."""
import io,json,os,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlencode
from tabulaintel.service import connection,create_user,application,bootstrap_owner,login
import secrets
from test_catalog_metrics import aggregate
URL=os.getenv("ARGUS_TEST_POSTGRES_URL")
@unittest.skipUnless(URL,"Postgres integration requires dedicated ephemeral test URL")
class PostgresServiceTests(unittest.TestCase):
 def test_full_service_path(self):
  db=connection(URL);owner_password=secrets.token_urlsafe(32)
  self.assertTrue(bootstrap_owner(db,"pg-owner",owner_password));self.assertFalse(bootstrap_owner(db,"other-owner",secrets.token_urlsafe(32)))
  self.assertFalse(bootstrap_owner(db,"pg-owner",secrets.token_urlsafe(32)));self.assertEqual(login(db,"pg-owner",owner_password)["role"],"admin")
  create_user(db,"pg-analyst","temporary-test-password","analyst");create_user(db,"pg-reader","temporary-test-password","viewer");db.close()
  calls=[]
  def fetch():calls.append(1);return "2026-12-23T19:50:15+00:00"
  app=application(URL,publisher_fetcher=fetch,catalog_fetcher=aggregate)
  def req(method,path,data=None,token="",query=""):
   raw=b"" if data is None else json.dumps(data).encode()
   env={"REQUEST_METHOD":method,"PATH_INFO":path,"QUERY_STRING":query,"CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw),"HTTP_AUTHORIZATION":"Bearer "+token if token else ""}
   state=[];body=b"".join(app(env,lambda st,h:state.append(st)));return int(state[0].split()[0]),json.loads(body)
  self.assertEqual(req("GET","/health")[0],200)
  token=req("POST","/api/login",{"username":"pg-analyst","password":"temporary-test-password"})[1]["token"]
  viewer=req("POST","/api/login",{"username":"pg-reader","password":"temporary-test-password"})[1]["token"]
  fixture=json.loads((Path(__file__).resolve().parents[1]/"examples/argus-report.json").read_text())
  for o in fixture["observations"]:
   o["expires_at"]=(datetime.now(timezone.utc)+timedelta(days=10)).isoformat()
  self.assertEqual(req("POST","/api/ingest",fixture,viewer)[0],403)
  self.assertEqual(req("POST","/api/ingest",fixture,token)[1]["added"],2)
  self.assertEqual(req("POST","/api/ingest",fixture,token)[1]["duplicates"],2)
  q=urlencode({"campaign":"TRAINING-01","as_of":(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()})
  s,rows=req("GET","/api/timeline",token=token,query=q);self.assertEqual(s,200);self.assertEqual(len(rows),2)
  self.assertEqual(req("POST","/api/review",{"id":rows[0]["id"],"status":"accepted","rationale":"Fictional review"},token)[0],200)
  self.assertEqual(req("POST","/api/publisher/refresh",{},token)[0],200)
  self.assertEqual(req("POST","/api/publisher/refresh",{},token)[0],200);self.assertEqual(len(calls),1)
  self.assertEqual(req("POST","/api/catalog/refresh",{},viewer)[0],403)
  self.assertEqual(req("POST","/api/catalog/refresh",{},token)[1]["metrics"],aggregate())
  app=application(URL,publisher_fetcher=fetch,catalog_fetcher=aggregate)
  self.assertEqual(req("GET","/api/catalog",token=viewer)[1]["metrics"],aggregate())
  self.assertEqual(len(req("GET","/api/events",token=viewer,query=q)[1]),1)
  self.assertEqual(req("GET","/api/publisher",token=viewer)[1]["mirror_pushed_at"],"2026-12-23T19:50:15+00:00")
  self.assertEqual(req("POST","/api/logout",{},token)[0],200)
  self.assertEqual(req("GET","/api/campaigns",token=token)[0],401)
