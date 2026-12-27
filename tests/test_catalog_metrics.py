"""Official-mirror projection, failure preservation and network bounds (no live IO in CI)."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tabulaintel.catalog_metrics import (ENDPOINT, MAX_BYTES, BUCKETS, TTL, summarize, validate_metrics,
                                         fetch_metrics, refresh, status)
from tabulaintel.service import connection

def fixture():
    dates = ["2026-12-23", "2026-11-23", "2026-10-15", "2026-01-20", "2024-01-01"]
    return {"catalogVersion":"2026.12.23","dateReleased":"2026-12-23T17:48:01.4745Z",
            "count":5,"vulnerabilities":[{"dateAdded":d,"knownRansomwareCampaignUse":"Known" if i==0 else "Unknown",
             "test-only-raw-data":"DO NOT RETAIN THIS PLACEHOLDER"} for i,d in enumerate(dates)]}

def aggregate():
    return summarize(json.dumps(fixture()).encode())

class FakeResponse(io.BytesIO):
    status = 200
    def geturl(self):return ENDPOINT

class CatalogMetricsTests(unittest.TestCase):
    def test_projection_exact_and_no_raw_fields(self):
        x=aggregate()
        self.assertEqual(x,{"released_at":"2026-12-23T17:48:01.474500Z","total":5,
                            "age_buckets":dict(zip(BUCKETS,(2,1,1,1))),
                            "ransomware_use":{"known":1,"unknown":4}})
        self.assertNotIn("PLACEHOLDER",json.dumps(x))
        self.assertEqual(validate_metrics(x),x)
        with self.assertRaises(ValueError):validate_metrics(dict(x,entry="not allowed"))
        x["age_buckets"][BUCKETS[0]]=True
        with self.assertRaises(ValueError):validate_metrics(x)
    def test_reject_invalid_catalog(self):
        for adjust in (
            lambda x:x.update(count=6),lambda x:x.update(count=True),
            lambda x:x.update(dateReleased="2026-12-23T17:48:01"),
            lambda x:x.update(catalogVersion=42),
            lambda x:x["vulnerabilities"][0].update(dateAdded="2027-01-01"),
            lambda x:x["vulnerabilities"][0].update(dateAdded="2026-02-30"),
            lambda x:x["vulnerabilities"][0].update(knownRansomwareCampaignUse="Maybe"),
            lambda x:x["vulnerabilities"][0].pop("dateAdded")):
            with self.subTest(adjust=adjust):
                x=fixture();adjust(x)
                with self.assertRaises(ValueError):summarize(json.dumps(x).encode())
        with self.assertRaises(ValueError):summarize(b'{"count":1,"count":2}')
        with self.assertRaises(ValueError):summarize(b'x'*(MAX_BYTES+1))
        with self.assertRaises(ValueError):summarize(b'{"x":NaN}')
    def test_fetch_fixed_destination_and_response_limit(self):
        with patch("tabulaintel.catalog_metrics.build_opener") as opener:
            opener.return_value.open.return_value=FakeResponse(json.dumps(fixture()).encode())
            self.assertEqual(fetch_metrics(),aggregate())
            request=opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,ENDPOINT);self.assertEqual(request.get_method(),"GET")
            self.assertEqual(opener.return_value.open.call_args.kwargs["timeout"],8)
            self.assertIsNone(opener.call_args.args[0].redirect_request(None,None,None,None,None,None))
            opener.return_value.open.return_value=FakeResponse(b'x'*(MAX_BYTES+1))
            with self.assertRaises(ValueError):fetch_metrics()
            other=FakeResponse(b'{}');other.geturl=lambda:"https://example.invalid/"
            opener.return_value.open.return_value=other
            with self.assertRaises(ValueError):fetch_metrics()
    def test_cache_persists_and_failure_never_leaks(self):
        with tempfile.TemporaryDirectory() as temp:
            path=str(Path(temp)/"catalog.sqlite")
            db=connection(path);self.assertIsNone(status(db)["metrics"]);calls=[]
            def good():calls.append("ok");return aggregate()
            self.assertEqual(refresh(db,good)["metrics"],aggregate())
            self.assertTrue(refresh(db,good)["fresh"])
            self.assertEqual(calls,["ok"])
            raw=db.execute("SELECT snapshot_json FROM argus_catalog_metrics WHERE id=1").fetchone()[0]
            self.assertNotIn("PLACEHOLDER",raw)
            with db:db.execute("UPDATE argus_catalog_metrics SET checked_at=0,last_success=0")
            db.close();db=connection(path)
            def bad():raise OSError("raw exception must not leak")
            failed=refresh(db,bad)
            self.assertEqual(failed["metrics"],aggregate());self.assertFalse(failed["fresh"])
            self.assertEqual(failed["error"],"Catalog unavailable or invalid")
            self.assertNotIn("raw exception",json.dumps(failed))
            with db:db.execute("UPDATE argus_catalog_metrics SET checked_at=0,lease_until=9999999999,lease_id='another-worker'")
            self.assertTrue(refresh(db,good)["refresh_in_progress"])
            self.assertEqual(calls,["ok"])
            db.close()
