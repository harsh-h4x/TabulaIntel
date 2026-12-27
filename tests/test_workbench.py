import unittest, tempfile, json
from pathlib import Path
from tabulaintel.cli import connect, ingest, report, review, dashboard, brief, parse_timestamp
class CaseTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.db=connect(Path(self.tmp.name)/"case.db")
  self.fixture=Path(__file__).resolve().parents[1]/"examples"/"case.json"
 def tearDown(self):
  self.db.close();self.tmp.cleanup()
 def test_ingest(self):
  self.assertEqual(ingest(self.db,self.fixture)["added"],3)
  self.assertEqual(report(self.db,"LAB-001")["counts"]["pending"],3)
 def test_dedup(self):
  ingest(self.db,self.fixture);self.assertEqual(ingest(self.db,self.fixture)["duplicates"],3)
 def test_timezone(self):
  self.assertEqual(parse_timestamp("2026-01-01T10:00:00+05:30"),"2026-01-01T04:30:00+00:00")
 def test_naive_rejected(self):
  with self.assertRaises(ValueError):parse_timestamp("2026-01-01T10:00:00")
 def test_review(self):
  ingest(self.db,self.fixture);row=report(self.db,"LAB-001")["evidence"][0]
  review(self.db,"LAB-001",row["digest"],"accepted","Test","Synthetic review")
  r=report(self.db,"LAB-001"); self.assertEqual(r["counts"]["accepted"],1);self.assertIn(row["observation"],brief(r))
  self.assertNotIn(r["evidence"][1]["observation"],brief(r))
 def test_missing_case(self):
  with self.assertRaises(ValueError):report(self.db,"bad")
 def test_missing_evidence(self):
  with self.assertRaises(ValueError):review(self.db,"bad","bad","accepted","x","y")
 def test_html_escape(self):
  ingest(self.db,self.fixture);r=report(self.db,"LAB-001");r["evidence"][0]["observation"]="<script>alert(1)</script>"
  self.assertIn("&lt;script&gt;",dashboard(r));self.assertNotIn("<script>",dashboard(r))
 def test_invalid_transaction(self):
  x=json.loads(self.fixture.read_text());x["records"][-1]["confidence"]=101
  p=Path(self.tmp.name)/"bad.json";p.write_text(json.dumps(x))
  with self.assertRaises(ValueError):ingest(self.db,p)
  with self.assertRaises(ValueError):report(self.db,"LAB-001")
 def test_duplicate_key(self):
  p=Path(self.tmp.name)/"bad.json";p.write_text('{"case_id":"x","case_id":"y"}')
  with self.assertRaises(ValueError):ingest(self.db,p)
