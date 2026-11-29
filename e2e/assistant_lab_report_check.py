# Browser check for phase 5: the lab_report card in the chat and its "View report image" button. Needs both vite dev servers (5173 portal, 5174 assistant) + playwright.
# API is mocked: the check verifies what the CHAT shows (server-built text, button only when an image exists) and what the PORTAL PAGE does with the button
# (opens /patient/print/radiology-report?id=<id> with its own session, accepts only a whole-number id above 0, ignores a bad message).
import json, sys
from playwright.sync_api import sync_playwright

IMAGE_ONLY = {"type": "lab_report", "message": "Report RAD-0002: Chest X-ray (2026-11-24)\nThe written result is not available here. The report image is available.",
              "report": {"report_id": 12, "report_no": "RAD-0002", "test_name": "Chest X-ray", "kind": "radiology", "date": "2026-11-24", "has_image": True, "rule": "image_only", "view_image_label": "View report image"}}
TEXT_ONLY = {"type": "lab_report", "message": "Report LAB-0001: CBC (2026-11-20)\nResults:\n• Hemoglobin: 13.5 g/dL (reference: 12-16)",
             "report": {"report_id": 3, "report_no": "LAB-0001", "test_name": "CBC", "kind": "lab", "date": "2026-11-20", "has_image": False, "rule": "text", "view_image_label": "View report image"}}
seen = {"messages": []}


def handle(route):
    req = route.request; url = req.url
    if ":5173" in url or ":5174" in url:
        return route.continue_()
    cors = {"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*"}
    if req.method == "OPTIONS":
        return route.fulfill(status=204, headers=cors)
    body = {}
    if req.method == "POST" and url.endswith("/messages"):
        data = req.post_data_json; seen["messages"].append(data)
        card = IMAGE_ONLY if "xray" in data["message"].lower() else TEXT_ONLY
        body = {"answer": card["message"], "language": "english", "structured": card}
    elif req.method == "POST" and url.rstrip("/").endswith("/chat/sessions"):
        body = {"id": "1", "title": "New conversation"}
    elif url.rstrip("/").endswith("/chat/sessions") or "chat/sessions?" in url:
        body = []
    elif url.endswith("/patient/hospital"):
        body = {"phone": "021-111-222", "emergency_number": "021-555-0100"}
    route.fulfill(status=200, content_type="application/json", headers=cors, body=json.dumps(body))


def send(f, text):
    f.locator("textarea").fill(text); f.locator("textarea").press("Enter")


with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1440, "height": 1000})
    ctx.add_init_script("if(!sessionStorage.getItem('ch_session')) sessionStorage.setItem('ch_session', JSON.stringify({token:'portal-token',user:{id:5,role:'patient',full_name:'Ayesha Khan'}}));")
    pg = ctx.new_page(); pg.route("**/*", handle); pg.goto("http://localhost:5173/patient/assistant"); pg.wait_for_timeout(2500)
    f = pg.frames[1]
    # 1) a text report: shown with its number, no image button
    send(f, "show my cbc report"); f.get_by_text("Report LAB-0001").wait_for(timeout=8000)
    text_shown = f.get_by_text("Hemoglobin: 13.5 g/dL").count() == 1
    no_button = f.get_by_test_id("view-report-image").count() == 0
    # 2) an image-only report: the fixed line and the button; the button opens the portal's report page in a new tab for report 12
    send(f, "show my xray report"); f.get_by_text("Report RAD-0002").wait_for(timeout=8000)
    fixed_line = f.get_by_text("The written result is not available here").count() == 1
    button = f.get_by_test_id("view-report-image")
    button.wait_for(timeout=5000)
    with ctx.expect_page() as popup:
        button.click()
    opened = popup.value; opened.wait_for_load_state()
    right_page = opened.url.endswith("/patient/print/radiology-report?id=12")
    opened.close()
    # 3) a bad message from the frame (id 0, text id, id as array) opens nothing
    before = len(ctx.pages)
    for bad in ({"reportId": 0}, {"reportId": "12"}, {"reportId": [12]}, {}):
        f.evaluate("(m) => window.parent.postMessage({ type: 'medical-assistant-open-report', ...m }, '*')", bad)
    pg.wait_for_timeout(800)
    ignored = len(ctx.pages) == before
    pg.screenshot(path="/home/claude/test/lab_report_chat.png")
    checks = {"text report shown with its number and values": text_shown, "no button without an image": no_button, "image-only line shown": fixed_line,
              "button opens the radiology report page for id 12": right_page, "bad ids open nothing": ignored}
    print(checks); b.close(); sys.exit(0 if all(checks.values()) else 1)
