import tempfile,unittest,io,json
from pathlib import Path
from tabulaintel.service import connection,create_user,application
from tabulaintel.publisher import status,refresh,TTL
class PublisherTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.db=connection(Path(self.t.name)/"test")
 def tearDown(self):self.db.close();self.t.cleanup()
 def test_uncached(self):self.assertIsNone(status(self.db)["last_success_at"])
 def test_success_cache(self):
  calls=[]
  def check():calls.append(1);return "2026-12-23T19:50:15+00:00"
  out=refresh(self.db,check);assert out["fresh"];self.assertEqual(out["mirror_pushed_at"],"2026-12-23T19:50:15+00:00")
  refresh(self.db,check);self.assertEqual(len(calls),1)
 def test_failure_keeps_previous(self):
  refresh(self.db,lambda:"2026-12-23T19:50:15+00:00")
  with self.db:self.db.execute("UPDATE argus_publisher SET checked_at=0,last_success=0")
  def fail():raise OSError("unavailable")
  x=refresh(self.db,fail);self.assertFalse(x["fresh"]);self.assertIsNotNone(x["error"]);self.assertEqual(x["mirror_pushed_at"],"2026-12-23T19:50:15+00:00")
 def test_refresh_lease(self):
  with self.db:self.db.execute("INSERT INTO argus_publisher(id,refresh_lease) VALUES(1,9999999999)")
  calls=[];refresh(self.db,lambda:calls.append(1));self.assertEqual(calls,[])
