import unittest
from tabulaintel.storage import verified_tls_url
class StorageGuardTests(unittest.TestCase):
 def test_reject_local_or_unverified(self):
  for x in ("local.db","postgresql://localhost/db","postgresql://localhost/db?sslmode=require","postgresql://localhost/db?sslmode=verify-full","postgresql:///db?sslmode=verify-full&sslrootcert=system"):
   self.assertFalse(verified_tls_url(x))
 def test_verified_tls_configuration(self):
  self.assertTrue(verified_tls_url("postgresql://db.example.test/db?sslmode=verify-full&sslrootcert=system"))
 def test_hosted_entrypoint_rejects_non_postgres_without_connection(self):
  import importlib.util,os
  from pathlib import Path
  from unittest.mock import patch
  path=Path(__file__).resolve().parents[1]/"api/index.py"
  spec=importlib.util.spec_from_file_location("argus_test_entry",path)
  module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  states=[]
  with patch.dict(os.environ,{"DATABASE_URL":"local.db"}):
   body=b"".join(module.app({},lambda status,headers:states.append(status)))
  self.assertEqual(states,["503 Service Unavailable"]);self.assertIn(b"configuration unavailable",body)

 def test_hosted_entrypoint_rejects_partial_bootstrap(self):
  import importlib.util,os
  from pathlib import Path
  from unittest.mock import patch
  spec=importlib.util.spec_from_file_location("argus_test_entry",Path(__file__).resolve().parents[1]/"api/index.py")
  module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  state=[]
  with patch.dict(os.environ,{"DATABASE_URL":"postgresql://db.example.test/db?sslmode=verify-full&sslrootcert=system","ARGUS_BOOTSTRAP_USER":"owner"},clear=True):
   module.app({},lambda status,headers:state.append(status))
  self.assertEqual(state,["503 Service Unavailable"])
