"""Actual localhost browser exercise against the authenticated service."""
import json,tempfile,os
from datetime import datetime,timedelta,timezone
from pathlib import Path
from threading import Thread
from wsgiref.simple_server import make_server
from playwright.sync_api import sync_playwright
from tabulaintel.service import connection,create_user,application
base=Path(__file__).resolve().parents[1]
fixture=json.loads((base/"examples"/"argus-report.json").read_text())
for o in fixture["observations"]:o["expires_at"]=(datetime.now(timezone.utc)+timedelta(days=10)).isoformat()
with tempfile.TemporaryDirectory() as temp:
 path=str(Path(temp)/"browser.sqlite")
 db=connection(path);create_user(db,"analyst","fixture-only-password","analyst");create_user(db,"reader","fixture-only-password","viewer");db.close()
 server=make_server("127.0.0.1",0,application(path))
 Thread(target=server.serve_forever,daemon=True).start()
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_BIN"),headless=True,args=["--no-sandbox"])
  page=b.new_page();page.goto(f"http://127.0.0.1:{server.server_port}/")
  def sign_in(username):
   page.locator("#user").fill(username);page.locator("#password").fill("fixture-only-password");page.get_by_role("button",name="Sign in").click()
   page.wait_for_function("name => document.querySelector('#identity').textContent.includes('Signed in as '+name+' (')",arg=username)
  sign_in("analyst")
  page.locator("#report").fill(json.dumps(fixture));page.locator("#ingest").click()
  page.wait_for_function("document.querySelector('#status').textContent.includes('2 imported')")
  page.locator("#timeline").click();page.wait_for_function("document.querySelectorAll('#rows article').length===2")
  card=page.locator("#rows article").first;card.get_by_role("textbox",name="Review rationale").fill("Reviewed fictional report");card.get_by_role("button",name="Save review").click()
  page.wait_for_function("document.querySelector('#rows article').textContent.includes('Review: accepted')")
  with page.expect_download() as dl:page.locator("#events").click()
  output=json.load(open(dl.value.path()));assert len(output)==1
  page.locator("#logout").click();page.wait_for_function("!document.querySelector('#login').hidden")
  sign_in("reader");assert page.locator("#writer").is_hidden()
  page.locator("#timeline").click();page.wait_for_function("document.querySelectorAll('#rows article').length===2")
  assert page.locator("#rows button").count()==0
  b.close()
 server.shutdown()
print("Authenticated browser workflow: login, import, timeline, review, export, viewer restriction passed.")
