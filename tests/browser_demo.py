"""Actual static browser exercise using the synthetic fixture."""
import json
from pathlib import Path
from threading import Thread
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from playwright.sync_api import sync_playwright
import os
base=Path(__file__).resolve().parents[1]
server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(base/"docs")))
Thread(target=server.serve_forever,daemon=True).start()
with sync_playwright() as p:
    binary=os.environ.get("CHROMIUM_BIN")
    b=p.chromium.launch(executable_path=binary,headless=True,args=["--no-sandbox"])
    (base/"docs/media").mkdir(parents=True,exist_ok=True)
    page=b.new_page(viewport={"width":1440,"height":1020},device_scale_factor=1)
    page.goto(f"http://127.0.0.1:{server.server_port}/",wait_until="networkidle")
    page.locator("#fixture").click()
    page.wait_for_function("document.querySelector('#status').textContent.includes('2 imported')")
    page.screenshot(path=str(base/"docs/media/argus-intake.png"),full_page=False)
    page.locator("#fixture").click()
    page.wait_for_function("document.querySelector('#status').textContent.includes('2 duplicates')")
    card=page.locator(".card").first
    card.get_by_label("Reviewer").fill("Demo Analyst")
    card.get_by_label("Rationale").fill("Reviewed synthetic exercise")
    card.get_by_role("button",name="Record review").click()
    page.wait_for_function("document.querySelector('#status').textContent.includes('Review saved')")
    page.screenshot(path=str(base/"docs/media/argus-review.png"),full_page=False)
    with page.expect_download() as dl:
        page.locator("#events").click()
    out=json.load(open(dl.value.path()))
    assert len(out)==1 and out[0]["source"]=="argus-intelligence" and "note" not in out[0]
    page.locator("#asof").fill("2027-02-01T10:00")
    with page.expect_download() as dl:
        page.locator("#events").click()
    assert json.load(open(dl.value.path()))==[]
    b.close()
server.shutdown()
print("Browser scenario passed: import, dedup, review, event export, expiry exclusion")

from PIL import Image
frames=[Image.open(base/"docs/media"/p).convert("RGB").resize((1008,714)) for p in ("argus-intake.png","argus-review.png")]
frames[0].save(base/"docs/media/argus-workflow.gif",save_all=True,append_images=frames[1:],duration=[1800,2300],loop=0,optimize=True)
