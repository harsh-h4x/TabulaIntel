import json,tempfile,unittest
from pathlib import Path
from tabulaintel.argus import db_open, import_report,timeline,record_review,events,brief
class ArgusTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.db=db_open(Path(self.tmp.name)/"argus.db")
  self.path=Path(__file__).resolve().parents[1]/"examples"/"argus-report.json"
  self.asof="2026-12-27T10:00:00Z"; self.c="TRAINING-01"
  import_report(self.db,self.path)
 def tearDown(self):self.db.close();self.tmp.cleanup()
 def test_dedup(self):self.assertEqual(import_report(self.db,self.path)["duplicates"],2)
 def test_timeline_future(self):self.assertEqual(timeline(self.db,self.c,"2026-12-20T09:00:00Z"),[])
 def test_pending_events(self):self.assertEqual(events(self.db,self.c,self.asof),[])
 def test_review_cutoff(self):
  row=timeline(self.db,self.c,self.asof)[0]; record_review(self.db,row["id"],"2026-12-26T01:00:00Z","accepted","demo","checked")
  self.assertEqual(events(self.db,self.c,"2026-12-25T10:00:00Z"),[])
  e=events(self.db,self.c,self.asof);self.assertEqual(len(e),1)
  self.assertEqual(e[0]["source"],"argus-intelligence");self.assertNotIn(row["note"],json.dumps(e))
  self.assertEqual(events(self.db,self.c,"2027-02-01T10:00:00Z"),[])
  self.assertIn(row["note"],brief(self.db,self.c,self.asof))
 def test_rejected_later(self):
  row=timeline(self.db,self.c,self.asof)[0]
  record_review(self.db,row["id"],"2026-12-25T01:00:00Z","accepted","demo","checked")
  record_review(self.db,row["id"],"2026-12-26T01:00:00Z","rejected","demo","corrected")
  self.assertEqual(events(self.db,self.c,self.asof),[])
 def test_invalid_type(self):
  x=json.loads(self.path.read_text());x["observations"][0]["event_type"]="unknown"
  bad=Path(self.tmp.name)/"bad.json";bad.write_text(json.dumps(x))
  with self.assertRaises(ValueError):import_report(self.db,bad)
 def test_no_early_review(self):
  row=timeline(self.db,self.c,self.asof)[0]
  with self.assertRaises(ValueError):record_review(self.db,row["id"],"2026-12-01T00:00:00Z","accepted","x","x")
 def test_source_receipt(self):
  p=Path(self.tmp.name)/"copy.json";p.write_text(json.dumps(json.loads(self.path.read_text()),indent=2));self.assertEqual(import_report(self.db,p)["duplicates"],2)
  self.assertEqual(len(timeline(self.db,self.c,self.asof)[0]["source_blobs"]),2)
