"""Actual localhost browser exercise against the authenticated service."""
import json,tempfile,os
from datetime import datetime,timedelta,timezone
from pathlib import Path
from threading import Thread
from wsgiref.simple_server import make_server
from playwright.sync_api import sync_playwright, expect
from tabulaintel.service import connection,create_user,application
from test_catalog_metrics import aggregate
base=Path(__file__).resolve().parents[1]
fixture=json.loads((base/"examples"/"argus-report.json").read_text())
for o in fixture["observations"]:o["expires_at"]=(datetime.now(timezone.utc)+timedelta(days=10)).isoformat()
with tempfile.TemporaryDirectory() as temp:
 path=str(Path(temp)/"browser.sqlite")
 db=connection(path);create_user(db,"analyst","fixture-only-password","analyst");create_user(db,"reader","fixture-only-password","viewer");db.close()
 server=make_server("127.0.0.1",0,application(path,publisher_fetcher=lambda:"2026-12-23T19:50:15+00:00",catalog_fetcher=aggregate))
 Thread(target=server.serve_forever,daemon=True).start()
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_BIN"),headless=True,args=["--no-sandbox"])
  page=b.new_page();page.goto(f"http://127.0.0.1:{server.server_port}/")
  def sign_in(username):
   page.locator("#user").fill(username);page.locator("#password").fill("fixture-only-password");page.get_by_role("button",name="Sign in").click()
   expect(page.locator("#identity")).to_contain_text("Signed in as "+username+" (")
  sign_in("analyst")
  page.locator("#publisher-refresh").click();expect(page.locator("#publisher-status")).to_contain_text("2026-12-23T19:50:15")
  page.locator("#catalog-refresh").click();expect(page.locator("#catalog-results")).to_contain_text("Total records")
  expect(page.locator("#catalog-results")).to_contain_text("2026-12-23T17:48:01.474500Z")
  expect(page.locator("#catalog-results")).to_contain_text("Known ransomware-use share of catalog")
  expect(page.locator("#catalog-results")).to_contain_text("%")
  page.locator("#report").fill(json.dumps(fixture));page.locator("#ingest").click()
  expect(page.locator("#status")).to_contain_text("2 imported")
  page.locator("#timeline").click();expect(page.locator("#rows article")).to_have_count(2)
  card=page.locator("#rows article").first;card.get_by_role("textbox",name="Review rationale").fill("Reviewed fictional report");card.get_by_role("button",name="Save review").click()
  expect(page.locator("#rows article").first).to_contain_text("Review: accepted")
  with page.expect_download() as dl:page.locator("#events").click()
  output=json.load(open(dl.value.path()));assert len(output)==1
  page.locator("#logout").click();expect(page.locator("#login")).to_be_visible()
  sign_in("reader");assert page.locator("#writer").is_hidden()
  assert page.locator("#catalog-refresh").is_hidden()
  page.locator("#catalog").click();expect(page.locator("#catalog-results")).to_contain_text("Known ransomware use")
  page.locator("#timeline").click();expect(page.locator("#rows article")).to_have_count(2)
  assert page.locator("#rows button").count()==0
  b.close()
 server.shutdown()
print("Authenticated browser workflow: login, import, timeline, review, export, aggregate catalog cache and viewer restriction passed.")
