"""AC-01 and AC-10 from the page.

Arguments: part of a repository's display name, and `open` or `excluded`.
"""

import json
import re
import sys
import uuid

from playwright.sync_api import sync_playwright

name, mode = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1200, "height": 2000})
    page.goto("http://frontend:8080/", wait_until="networkidle")
    repo = page.get_by_label("Repository")
    value = repo.locator("option", has_text=name).first.get_attribute("value")
    repo.select_option(value)
    section = page.get_by_role("region", name="Investigate")
    section.wait_for(timeout=30000)
    section.get_by_text(re.compile("Index ready")).wait_for(timeout=60000)
    out = {"status": section.get_by_text(re.compile("Index ready")).inner_text()}
    connection = section.get_by_label("Investigation connection")
    if mode == "excluded":
        out["connection_disabled"] = connection.is_disabled()
        section.get_by_label("Question").fill("Where is the marker?")
        out["button_disabled"] = section.get_by_role(
            "button", name="Investigate"
        ).is_disabled()
    else:
        connection.select_option("mocklocal")
        section.get_by_label("Investigation model").select_option("mock-model:latest")
        section.get_by_label("Question").fill(
            f"Where is the marker? file=app.py T060[{uuid.uuid4().hex}]"
        )
        section.get_by_role("button", name="Investigate").click()
        section.get_by_text("Mock finding about app.py").wait_for(timeout=90000)
        out["finding_shown"] = True
        out["supported"] = section.get_by_text(re.compile("Supported:")).count() > 0
    page.screenshot(path=f"/data/page-{mode}-{name}.png", full_page=True)
    print(json.dumps(out))
    b.close()
