"""Records the demo on this Windows PC, whole screen -> out/<part>.mp4 (1920x1080). Set the display to 1920x1080 at 125 % first: the video is 16:9.
  python record.py live    the Bank Nusantara call: meeting window full screen, the app listening to out/live.wav as its microphone
The app is started here with its captions visible to capture (SHOW_IN_CAPTURE=1) and CDP on 9223 so the script can press its buttons.
Audio is not captured: edit.py lays out/live.wav back in, aligned on the frame where the meeting clock turns 00:01."""
import asyncio, ctypes, json, os, pathlib, subprocess, sys, time, wave

import imageio_ffmpeg
from playwright.async_api import async_playwright

HERE = pathlib.Path(__file__).parent.resolve(); OUT = HERE / "out"; APP = HERE.parent / "app"
DATA = pathlib.Path(os.environ["APPDATA"]) / "meeting-copilot"
FF = imageio_ffmpeg.get_ffmpeg_exe()
LEAD = 2.5  # seconds of silence before the meeting audio: MOSS drops what arrives before its session is ready


def mic_file():  # out/live.wav with LEAD s of silence in front, as the app's fake microphone
    src, dst = OUT / "live.wav", OUT / "live-mic.wav"
    with wave.open(str(src)) as r:
        p, frames = r.getparams(), r.readframes(r.getnframes())
    with wave.open(str(dst), "wb") as w:
        w.setparams(p); w.writeframes(b"\0" * int(LEAD * p.framerate) * p.sampwidth * p.nchannels + frames)
    return dst


def stop_app():  # every copy of this repo's Electron (a leftover copy holds port 9223 and the tray)
    subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process electron -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*meeting-copilot*' } | Stop-Process -Force"])
    time.sleep(2)


def start_app(mic, lw, lh, full=False):
    stop_app()
    # lw x lh = screen in CSS px. Caption pill (in a 560 px tall strip window, as main.js makes it) just above the meeting
    # window's 84 px toolbar; Brief panel over the participants sidebar (stage.html: 320 px column, 26 px margin)
    ow = min(1000, round(lw * 0.64))
    (DATA / "overlay.json").write_text(json.dumps({"x": (lw - ow) // 2, "y": lh - 84 - 10 - 546}))  # pill sits in the stage's caption band
    (DATA / "panels.json").write_text(json.dumps({"brief": {"x": lw - 318, "y": 78, "width": 292, "height": lh - 78 - 84 - 66 - 258}}))  # ends above the participant list (~250 px at the sidebar bottom)
    s = json.loads((DATA / "settings.json").read_text()); s.update(show="zh", me=True, them=False); (DATA / "settings.json").write_text(json.dumps(s))
    env = {**os.environ, "SHOW_IN_CAPTURE": "1", **({"DEMO_FULLSCREEN": "1"} if full else {})}
    return subprocess.Popen(["npx.cmd", "electron", ".", "--remote-debugging-port=9223", "--use-fake-device-for-media-stream",
                             f"--use-file-for-fake-audio-capture={mic}", "--use-fake-ui-for-media-stream"], cwd=APP, env=env)


def start_ffmpeg(name):
    # Desktop Duplication (ddagrab): steady 30 fps where gdigrab managed 16 at this size; no mouse pointer
    return subprocess.Popen([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "ddagrab=output_idx=0:framerate=30:draw_mouse=0,hwdownload,format=bgra",
                             "-vf", "scale=1920:1080:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", str(OUT / f"{name}.mp4")], stdin=subprocess.PIPE)


def stop_ffmpeg(p): p.stdin.write(b"q"); p.stdin.flush(); p.wait(30)


async def page(b, part):  # an app window by its page name
    for _ in range(60):
        for c in b.contexts:
            for pg in c.pages:
                if part in pg.url: return pg
        await asyncio.sleep(0.5)
    raise RuntimeError(f"no {part} window")


async def fullscreen(pg):
    """True full screen through Chrome's window API (--kiosk alone left the address bar and the desktop showing), then checks it:
    nothing but this page may be on screen, or the recording would show the user's own windows."""
    cdp = await pg.context.new_cdp_session(pg)
    wid = (await cdp.send("Browser.getWindowForTarget"))["windowId"]
    await cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "fullscreen"}})
    await asyncio.sleep(2)
    size = await pg.evaluate("[innerWidth, innerHeight, screen.width, screen.height]")
    assert size[0] == size[2] and size[1] == size[3], f"not full screen: {size}"
    assert abs(size[2] / size[3] - 16 / 9) < 0.01, f"screen is not 16:9 ({size[2]}x{size[3]}): set the display to 1920x1080"
    return size[2], size[3]


async def live(preview=False):
    """preview: set the screen up exactly as for the take, save out/preview.png, record nothing."""
    ctypes.windll.user32.SetCursorPos(10_000, 10_000)  # pointer into the corner, away from anything with a hover state
    async with async_playwright() as p:
        stage_b = await p.chromium.launch(headless=False, ignore_default_args=["--enable-automation"], args=["--kiosk", "--autoplay-policy=no-user-gesture-required"])
        stage = await (await stage_b.new_context(no_viewport=True)).new_page()
        await stage.goto((HERE / "stage.html").as_uri()); lw, lh = await fullscreen(stage)
        start_app(mic_file(), lw, lh)
        for _ in range(60):
            try: eb = await p.chromium.connect_over_cdp("http://localhost:9223"); break
            except Exception: await asyncio.sleep(1)
        home, overlay = await page(eb, "home.html"), await page(eb, "overlay.html")
        await asyncio.sleep(4)  # SSH tunnel up
        await home.evaluate("window.mc.win('min')")
        await stage.bring_to_front()
        await overlay.evaluate("window.mc.showBar()"); await overlay.evaluate("window.mc.panel('brief')")  # Brief + agenda checklist over the sidebar
        if preview:
            await stage.evaluate("start(0); t0 -= 35000"); await asyncio.sleep(3)
            subprocess.run([FF, "-v", "error", "-y", "-f", "gdigrab", "-draw_mouse", "0", "-i", "desktop", "-frames:v", "1", str(OUT / "preview.png")])
            await stage_b.close(); stop_app(); return
        rec = start_ffmpeg("live"); await asyncio.sleep(3)
        await overlay.evaluate("document.getElementById('start').click()")  # the app opens the (fake) mic: audio starts now
        await stage.evaluate(f"start({LEAD})")
        print("clicked Start", time.strftime("%H:%M:%S"), flush=True)
        dur = json.loads((OUT / "live.json").read_text(encoding="utf-8"))["duration"]
        await asyncio.sleep(LEAD + dur + 2)
        await overlay.evaluate("document.getElementById('rec').click()")  # stop: the app saves the recording and splits speakers
        await asyncio.sleep(8)
        stop_ffmpeg(rec); await stage_b.close()
        print("stopped; waiting for the app to work out who said what", flush=True)
        meta = await overlay.evaluate("(async () => { for (let i = 0; i < 90; i++) { const m = (await window.mc.meetings())[0]; if (m.status !== 'processing') return m; await new Promise(r => setTimeout(r, 2000)) } })()")
        print("meeting:", meta, flush=True)
    stop_app()

MEETING = "20261213-122334"  # take 4 of the live call
ASK = "上次会上我们答应了 Kumar 什么？什么时候给？"
REWRITE = "改成英文，发给 Kumar 和 Aisyah"


RESET = r"""
import json, sys, urllib.request
tok, mid = sys.argv[1], sys.argv[2]; M = "data/meetings/" + mid
names = {"S01": "陈磊", "S02": "Aisyah", "S03": "Kumar", "S04": "王工", "S05": "Daniel", "S06": "李娜"}
def post(path, body):
    r = urllib.request.Request("http://127.0.0.1:8620" + path, json.dumps(body).encode(), {"x-token": tok, "content-type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=300))
post(f"/meetings/{mid}/notes", {"regen": True, "segments": json.load(open(M + "/diarized.json"))["segments"],
     "title": json.load(open(M + "/notes.json")).get("title", ""), "names": names, "lang": "zh"})
post(f"/meetings/{mid}/meta", {"names": {k: v for k, v in names.items() if k not in ("S04", "S06")}})
"""


def reset_meeting():
    """Before a tour take: the far-mic speakers unnamed again (the take names them) and the notes + email back in Chinese (the take rewrites it in English)."""
    subprocess.run(["ssh", "ecs-jinkhye", f"cd /opt/meeting-copilot && python3 - \"$(grep ^APP_TOKEN= .env | cut -d= -f2-)\" {MEETING}"], input=RESET.encode(), check=True)
    (DATA / "meetings" / MEETING / "names.json").write_text(json.dumps({"S01": "陈磊", "S02": "Aisyah", "S03": "Kumar", "S05": "Daniel"}, ensure_ascii=False), encoding="utf-8")


async def until(pg, js, secs=120):  # wait_for_function evals a string, which the app's CSP blocks; evaluate() doesn't
    for _ in range(secs * 2):
        if await pg.evaluate(f"() => {js}"): return
        await asyncio.sleep(0.5)
    raise TimeoutError(js)


async def tour(preview=False):
    """The app itself, full screen over a dark backdrop: knowledge base, prep brief, the meeting just recorded (speakers, notes,
    minutes email rewritten in English), Ask with a citation that jumps back into the recording. out/app.mp4 + out/app.json (scene start times).
    preview: same steps, saves a screenshot per scene to out/tour-<scene>.png, records nothing and changes no data."""
    if not preview: reset_meeting()
    ctypes.windll.user32.SetCursorPos(10_000, 10_000)
    async with async_playwright() as p:
        bg_b = await p.chromium.launch(headless=False, ignore_default_args=["--enable-automation"], args=["--kiosk"])
        bg = await (await bg_b.new_context(no_viewport=True)).new_page()
        await bg.set_content("<body style='margin:0;background:#111216'>"); lw, lh = await fullscreen(bg)  # backdrop behind the app's acrylic glass
        start_app(OUT / "live-mic.wav", lw, lh, full=True)
        for _ in range(60):
            try: eb = await p.chromium.connect_over_cdp("http://localhost:9223"); break
            except Exception: await asyncio.sleep(1)
        home, overlay = await page(eb, "home.html"), await page(eb, "overlay.html")
        await overlay.evaluate("window.mc.win('close')")  # hide the caption pill: not part of these scenes
        await asyncio.sleep(6)  # SSH tunnel up, window settled full screen
        marks, rec, t0 = {}, None, time.time()
        try:
            async def scene(name, hold):
                marks[name] = round(time.time() - t0, 2)
                if preview: await asyncio.sleep(1.5); await home.screenshot(path=str(OUT / f"tour-{name}.png"))
                else: await asyncio.sleep(hold)
            if not preview: rec = start_ffmpeg("app"); t0 = time.time(); await asyncio.sleep(1)
            # 1 knowledge base
            await home.click("#kbOpen"); await home.wait_for_selector("#docs .doc"); await scene("kb", 6)
            # 2 prep brief
            await home.click(".nav[data-page=prep]"); await home.wait_for_selector("#pBrief:not([hidden])"); await scene("prep", 5)
            await home.evaluate("document.querySelector('#prep .pad').scrollTo({top: 9999, behavior: 'smooth'})"); await scene("prep2", 4)
            # 3 the meeting just recorded: transcript with names from voiceprints
            await home.click(".nav[data-page=meetings]"); await home.click(f".item[data-id='{MEETING}']"); await home.wait_for_selector("#tx .turn")
            await scene("meeting", 6)
            if not preview:  # the far-mic voices didn't match a voiceprint: name them once, the app remembers them for next time
                for sp, who in (("S04", "王工"), ("S06", "李娜")):
                    await home.click(f".person .field[data-s={sp}]"); await home.keyboard.press("Control+A"); await home.keyboard.type(who, delay=160); await home.keyboard.press("Enter"); await asyncio.sleep(1.5)
                await home.wait_for_selector("#tx .turn"); await scene("named", 3)
            await home.evaluate("document.querySelector('#tx').scrollBy({top: 700, behavior: 'smooth'})"); await scene("meeting2", 4)
            # 4 notes + minutes email
            await home.click("#txbar .tab[data-p=notes]"); await home.wait_for_selector("#tx .notes", timeout=180_000); await scene("notes", 6)
            await home.evaluate("document.querySelector('#tx .mailbox').open = true; document.querySelector('#tx .mailbox').scrollIntoView({behavior: 'smooth'})")
            await scene("email", 4)
            if not preview:
                await home.click("#tell input"); await home.keyboard.type(REWRITE, delay=110); await home.keyboard.press("Enter")
                await until(home, "!document.querySelector('#tell').classList.contains('busy')")
            await scene("email_en", 6)
            # 5 Ask, then the citation jumps into the recording
            await home.click(".nav[data-page=ask]"); await asyncio.sleep(1)
            await home.click("#q"); await home.keyboard.type(ASK, delay=110); await scene("ask", 1); await home.keyboard.press("Enter")
            await home.wait_for_selector("#thread .msg:last-child .srcs, #thread .msg:last-child .text", timeout=120_000)
            await until(home, "!document.querySelector('#thread .thinking')"); await scene("answer", 7)
            # the citation into this meeting at its latest moment (Kumar asking for the RMiT mapping), not the oldest doc
            i = await home.evaluate("""() => { const b = [...document.querySelectorAll('#thread .msg:last-child .src')], t = x => { const m = x.textContent.match(/(\\d+):(\\d\\d)\\s*$/); return m ? +m[1] * 60 + +m[2] : -1 }
                return b.reduce((best, x, i) => t(x) > t(b[best]) ? i : best, 0) }""")
            cite = (await home.query_selector_all("#thread .msg:last-child .src"))[i] if await home.query_selector("#thread .src") else None
            if cite: await cite.click(); await asyncio.sleep(1); await scene("cited", 5)
        finally:  # on any failure too: nothing may stay on screen or keep recording
            if rec: stop_ffmpeg(rec)
            await bg_b.close(); stop_app()
        (OUT / ("tour-marks.json" if preview else "app.json")).write_text(json.dumps(marks, indent=1))


async def studio():
    """openJiuwen AgentStudio, where the app's AI steps live: the agent, the 5 workflows, then the Ask Library canvas.
    Needs the console tunnelled: ssh -N -L 18088:127.0.0.1:80 ecs-jinkhye. out/studio.mp4 + out/studio.json."""
    ctypes.windll.user32.SetCursorPos(10_000, 10_000)
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=False, ignore_default_args=["--enable-automation"], args=["--kiosk"])
        pg = await (await b.new_context(no_viewport=True, locale="zh-CN")).new_page()
        marks, rec = {}, None
        try:
            await pg.goto("http://127.0.0.1:18088/openjiuwen/", wait_until="networkidle"); _, lh = await fullscreen(pg)
            if not await pg.locator("#select-template").is_visible(): await pg.mouse.click(30, lh - 50); await asyncio.sleep(1)  # menu starts collapsed: its toggle sits bottom-left
            await pg.locator("#select-template").click(); await asyncio.sleep(0.8)
            await pg.locator(".ant-select-item", has_text="Meeting Copilot").first.click(); await asyncio.sleep(1.5)
            await pg.get_by_text("智能体管理", exact=True).first.click(); await asyncio.sleep(3)
            rec = start_ffmpeg("studio"); t0 = time.time(); await asyncio.sleep(1)
            marks["agent"] = 0; await asyncio.sleep(4)
            await pg.get_by_text("工作流", exact=True).first.click(); marks["workflows"] = round(time.time() - t0, 2); await asyncio.sleep(3)
            await pg.mouse.wheel(0, 500); await asyncio.sleep(3)
            await pg.get_by_text("Ask Library", exact=True).first.click(); await pg.wait_for_selector("text=Answer with Citations", timeout=30_000)
            marks["canvas"] = round(time.time() - t0, 2); await asyncio.sleep(8)
        finally:
            if rec: stop_ffmpeg(rec)
            await b.close()
    (OUT / "studio.json").write_text(json.dumps(marks, indent=1))


if __name__ == "__main__":
    # keep the display on and the PC unlocked by idle while recording; Windows drops this when the script exits
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000002 | 0x00000001)  # ES_CONTINUOUS | DISPLAY | SYSTEM
    asyncio.run({"live": live, "preview": lambda: live(True), "tour": tour, "tour-preview": lambda: tour(True), "studio": studio}[sys.argv[1]]())
