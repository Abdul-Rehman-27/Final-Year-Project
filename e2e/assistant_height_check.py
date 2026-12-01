# Browser check for the full-height Medical assistant iframe. Needs both vite dev servers and `pip install playwright`.
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

CONVS=[{"id":"1","title":"Chest pain and tiredness","updated_at":"2026-11-28 04:30:00"},{"id":"2","title":"Visiting hours","updated_at":"2026-11-20 04:30:00"}]
LONG=[]
for i in range(14):
    LONG.append({"role":"user","content":f"Question number {i} about symptoms and how I feel today"})
    LONG.append({"role":"assistant","content":"This is a long answer. "*20})
SESSION={"token":"t","user":{"id":"p1","role":"patient","full_name":"Ayesha Khan"}}

def handle(route):
    url=route.request.url
    if ":5173" in url or (":5174" in url and "/api/" not in url):
        return route.continue_()
    body={}
    if url.rstrip("/").endswith("/chat/sessions") or "chat/sessions?" in url: body=CONVS
    elif "/chat/sessions/1" in url: body={"messages":LONG}
    route.fulfill(status=200,content_type="application/json",headers={"access-control-allow-origin":"*","access-control-allow-headers":"*"},body=json.dumps(body))

sizes={"desktop":(1440,900),"laptop-short":(1280,640),"tablet-wide":(1024,768),"tablet":(820,1180),"mobile":(390,844),"mobile-small":(360,740),"mobile-320":(320,700),"mobile-landscape":(844,390)}
ok=True
screenshots=Path("docs/design/medical-assistant/qa")
screenshots.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
    b=p.chromium.launch()
    for name,(w,h) in sizes.items():
        ctx=b.new_context(viewport={"width":w,"height":h})
        ctx.add_init_script(f"sessionStorage.setItem('ch_session', JSON.stringify({{token:'t',user:{json.dumps(SESSION['user'])}}})); localStorage.setItem('medical-assistant-session-id:p1','1');")
        pg=ctx.new_page(); console_errors=[]; pg.on("console",lambda message: console_errors.append(message.text) if message.type=="error" else None); pg.route("**/*",handle)
        pg.goto("http://localhost:5173/patient/assistant"); pg.wait_for_timeout(2500)
        fr=pg.frame_locator("iframe")
        info=pg.evaluate("""()=>{const f=document.querySelector('iframe');const r=f.getBoundingClientRect();return {frameH:r.height,frameTop:r.top,frameBottom:r.bottom,docW:document.documentElement.scrollWidth,vw:innerWidth,docH:document.documentElement.scrollHeight,vh:innerHeight}}""")
        pageX=info["docW"]-info["vw"]
        pageY=info["docH"]-info["vh"]
        expected=max(h,480)
        frameOK=abs(info["frameH"]-expected)<=1
        pageOK=pageX==0 and pageY==max(0,480-h)
        inner={}
        if len(pg.frames)>1:
            inner=pg.frames[1].evaluate("""()=>({chatOverflowX:document.documentElement.scrollWidth-innerWidth,chatOverflowY:document.documentElement.scrollHeight-innerHeight,scrollArea:[...document.querySelectorAll('div')].some(d=>getComputedStyle(d).overflowY==='auto'&&d.scrollHeight>d.clientHeight)})""")
        ok = ok and frameOK and pageOK and inner.get("chatOverflowX",1)==0 and not console_errors
        print(name,(w,h),"frame_h=",info["frameH"],"expected=",expected,"page_overflow_x=",pageX,"page_overflow_y=",pageY,"frame_ok=",frameOK,"page_ok=",pageOK,"assistant=",inner,"console_errors=",console_errors)
        pg.screenshot(path=str(screenshots/f"{name}.png"),full_page=True)
        assistant=pg.frames[1] if len(pg.frames)>1 else None
        if assistant:
            if w < 1024:
                assistant.get_by_role("button",name="Open chat history").evaluate("element => element.click()")
                drawer_open=assistant.evaluate("""()=>Boolean(document.querySelector('button.absolute.inset-0.z-30'))""")
                assistant.evaluate("""()=>document.querySelector('button.absolute.inset-0.z-30')?.click()""")
                drawer_closed=assistant.evaluate("""()=>!document.querySelector('button.absolute.inset-0.z-30')""")
                assistant.get_by_role("button",name="Open chat history").evaluate("element => element.click()")
                print(name,"drawer_open=",drawer_open,"overlay_closes=",drawer_closed)
                ok=ok and drawer_open and drawer_closed
            else:
                assistant.get_by_role("button",name="Close chat history").evaluate("element => element.click()")
                hidden=assistant.evaluate("""()=>getComputedStyle(document.querySelector('[aria-label="Chat history"]').parentElement).display==='none'""")
                plus=assistant.get_by_role("button",name="New chat").last.is_visible()
                assistant.get_by_role("button",name="Open chat history").evaluate("element => element.click()")
                print(name,"history_hides=",hidden,"header_new_chat=",plus)
                ok=ok and hidden and plus
            assistant.get_by_role("button",name="New chat").first.evaluate("element => element.click()")
            drawer_closed_after_new=assistant.evaluate("""()=>!document.querySelector('button.absolute.inset-0.z-30')""")
            pg.wait_for_timeout(300)
            empty=assistant.evaluate("""()=>({title:document.querySelector('h2')?.textContent,chipCount:[...document.querySelectorAll('button')].filter(b=>b.className.includes('border-dashed')).length,docX:document.documentElement.scrollWidth-innerWidth,scrollArea:[...document.querySelectorAll('div')].some(d=>getComputedStyle(d).overflowY==='auto'&&d.scrollHeight>d.clientHeight)})""")
            ok=ok and drawer_closed_after_new and empty["chipCount"]==4 and empty["docX"]==0
            print(name,"new_chat_closes_drawer=",drawer_closed_after_new,"empty_state=",empty)
            pg.screenshot(path=str(screenshots/f"{name}-empty.png"),full_page=True)
        ctx.close()
    b.close()
if not ok:
    raise SystemExit("One or more full-height iframe checks failed")
