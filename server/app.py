"""Meeting Copilot backend: holds the keys, relays live audio to MOSS, runs diarize.
Run: .venv/bin/uvicorn app:app --host 127.0.0.1 --port 8620   (laptop reaches it over an SSH tunnel)"""
import asyncio, json, os, pathlib, re, secrets, shutil, subprocess, time

import requests, websockets
from fastapi import BackgroundTasks, Body, FastAPI, File, Form, HTTPException, UploadFile, WebSocket, Header
from fastapi.responses import StreamingResponse

import library
import voices
from rules import clean_brief, clean_notes, when_of

HERE = pathlib.Path(__file__).parent
for line in (HERE / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip())
KEY, TOKEN = os.environ["MOSS_API_KEY"], os.environ["APP_TOKEN"]
DATA = HERE / "data" / "meetings"; DATA.mkdir(parents=True, exist_ok=True)
DOCS = HERE / "data" / "docs"; DOCS.mkdir(parents=True, exist_ok=True)
LANGS = {"zh", "en", "ja", "ko", "de", "fr", "es", "ru", "it", "pt", "tr", "el", "id", "ms"}
ID = re.compile(r"^[\w-]{1,64}$")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)  # no public API browser; also frees /docs for prep docs
indexing = {}  # doc id -> "indexing" | "error: ..." while a file is being read and embedded


def auth(token: str):
    if not secrets.compare_digest(token or "", TOKEN): raise HTTPException(401, "bad token")


@app.get("/health")
def health(): return {"ok": True}


def llm(messages, max_tokens=400, on_text=None):
    """Fast model, thinking off (~1.7 s vs ~4 s). With on_text, streams and calls on_text(text_so_far) per token."""
    r = requests.post(f"{os.environ['MODELARTS_BASE_URL']}/chat/completions", timeout=60, stream=bool(on_text),
                      headers={"Authorization": f"Bearer {os.environ['MODELARTS_API_KEY']}"},
                      json={"model": os.environ.get("FAST_MODEL", "deepseek-v4.1-flash-1017"), "max_tokens": max_tokens,
                            "chat_template_kwargs": {"thinking": False}, "messages": messages, "stream": bool(on_text)})
    r.raise_for_status()
    if not on_text: return r.json()["choices"][0]["message"]["content"].strip()
    out = ""
    for line in r.iter_lines():  # SSE: b"data: {...}"
        if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]": continue
        delta = (json.loads(line[5:])["choices"] or [{}])[0].get("delta", {}).get("content") or ""
        if delta: out += delta; on_text(out.strip())
    return out.strip()


STUDIO = json.loads((HERE / "data" / "studio.json").read_text()) if (HERE / "data" / "studio.json").exists() else {}  # from studio_setup.py


def studio(key, inputs, timeout=600):
    """Runs workflow `key` (notes / tidy / brief / draft) in openJiuwen AgentStudio's "Meeting Copilot" space; returns its End text.
    Trial-run mode, the same call the competition builds use: this Studio version's published-mode endpoint times out."""
    if not STUDIO: raise RuntimeError("AgentStudio not set up: run studio_setup.py")
    r = requests.post(f"{os.environ.get('STUDIO_URL', 'http://localhost:31111')}/v1/0/agent-manager/workflows/{STUDIO['workflows'][key]['id']}"
                      f"/conversations/conv-{secrets.token_hex(6)}", params={"workspace_id": STUDIO["workspace"]}, stream=True, timeout=timeout,
                      headers={"X-Auth-Token": "testUser|0", "Cookie": "AGENT_SID=testUser|0", "stream": "true", "X-Invoke-Mode": "DEBUG",
                               "X-Execution-Id": secrets.token_hex(16)}, json={"inputs": inputs})
    r.raise_for_status(); r.encoding = "utf-8"
    out = None
    for line in r.iter_lines(decode_unicode=True):  # SSE: one event per node; the End node's text arrives as message.summary
        if not line or not line.startswith("data:"): continue
        try: ev = json.loads(line[5:])
        except json.JSONDecodeError: continue
        d = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        st = d.get("status") if isinstance(d.get("status"), dict) else {}
        if ev.get("event") == "error" or st.get("code", 0) not in (0, 1): raise RuntimeError(f"Studio {key}: {json.dumps(d, ensure_ascii=False)[:300]}")
        if ev.get("event") == "message" and d.get("summary"): out = d["summary"]
    if out is None: raise RuntimeError(f"Studio {key}: no answer")
    return out


def is_zh(text):  # more Han characters than Latin words = Chinese (handles "我们用 openJiuwen 做 demo")
    return sum("一" <= c <= "鿿" for c in text) > len(re.findall(r"[A-Za-z]+", text))

CARDS, COACH = {"answer", "heads-up", "missing", "ask", "follow-up"}, {"ask", "missing"}
TALKS = {}  # meeting id -> one live conversation fed by both audio streams (mic + call), for the copilot cards


def new_talk():  # the agenda comes from the Prep page plan as it is when the meeting starts
    return {"lines": {}, "cards": [], "shown": [], "t0": time.time(), "last": 0, "busy": False, "n": 0,
            "agenda": read_plan()["agenda"], "done": [], "now": None, "abusy": False, "alast": 0}


class Translator:
    """Per live connection. While a sentence is spoken, translates its confirmed part every few characters
    (translation.partial); when it ends, streams the final translation (translation.partial ... then translation).
    `seq` goes up at every sentence end, so a late draft can never overwrite a newer line."""

    def __init__(self, ws, show, talk=None, who="mic"):
        self.ws, self.show, self.seq, self.busy, self.last = ws, show, 0, False, ""
        self.talk, self.who = talk if talk is not None else new_talk(), who

    def needed(self, text): return bool(text) and is_zh(text) != (self.show == "zh")  # else the app shows the original

    def prompt(self, text, unfinished):
        lang = "Simplified Chinese" if self.show == "zh" else "English"
        return [{"role": "system", "content": f"Translate this spoken meeting line into {lang}. Keep names and product terms. "
                 + ("The speaker has not finished the sentence; translate only what is there. " if unfinished else "")
                 + "Output only the translation."}, {"role": "user", "content": text}]

    def emit(self, action, data):
        return self.ws.send_text(json.dumps({"action": action, "data": data}, ensure_ascii=False))

    async def draft(self, stable):
        stable = stable.strip()
        if self.busy or not self.needed(stable) or len(stable) - len(self.last) < 6: return
        self.busy, self.last, seq = True, stable, self.seq
        try:
            t = await asyncio.to_thread(llm, self.prompt(stable, True), 200)
            if seq == self.seq: await self.emit("translation.partial", {"text": t})
        except Exception: pass  # drafts are best effort
        finally: self.busy = False

    async def copilot(self):
        """The assistant beside the user: after every line, rereads the whole conversation + all prep docs and may show ONE card:
        answer (a fact they asked about), heads-up (something said contradicts the notes), missing (a goal not raised yet), ask (a question to ask)."""
        t = self.talk
        if t["busy"]: return  # the running pass loops again for lines that arrive meanwhile
        t["busy"], n = True, -1
        try:
            while n != len(t["lines"]):
                n = len(t["lines"])
                # shortcut: every prep doc goes in whole; pick the meeting's own docs once Knowledge holds many customers
                docs = library.doc_texts()
                notes = "\n\n".join(f"[{i + 1}] {title}\n{text}" for i, (title, text) in enumerate(docs))
                convo = "\n".join(f"[{int(s) // 60}:{int(s) % 60:02d} {who}] {text}" for s, who, text in list(t["lines"].values()))
                acts, plan = open_actions()[:40], read_plan()
                promises = "\n".join(f"- {a['text']} (owner: {a['owner'] or 'not set'}, due: {a['due'] or 'not set'}, from the meeting on {a['when']})" for a in acts)
                quiet = time.time() - t["last"] < 45  # coaching cards (ask, missing) at most every 45 s; facts (answer, heads-up, follow-up) always show
                a = await asyncio.to_thread(llm, [
                    {"role": "system", "content": "You sit beside the user in a live meeting and quietly help. Lines marked mic come from the user's "
                     "microphone (the user, or anyone in the same room); lines marked call come from remote people. Work out who is who from what they say. "
                     "Given the latest lines, decide if ONE card would clearly help the user right now:\n"
                     "- answer: someone on the other side just asked about, or raised a concern about, a fact the notes state. text = what the user could "
                     "say, at most 2 short sentences, facts only from the notes.\n"
                     "- heads-up: something just said contradicts the notes (a number, date, scope, promise or price rule). text = the correct fact from the notes.\n"
                     "- missing: a goal, must-cover point or promise in the notes has not come up, AND the meeting is 15+ min in or someone is wrapping up. "
                     "text = the point to raise.\n"
                     "- ask: a short follow-up question that builds on something the other side just said (a vague answer, a hinted need, a new topic) "
                     "and moves toward the notes' goals. Never to raise a goal out of nowhere: that is missing.\n"
                     "- follow-up: what is being discussed now touches an open action item from an earlier meeting (listed below). text = the item, "
                     "its owner and due date and that it is still open, e.g. \"Still open from 9 Dec: Ray to send the on-prem quote by Friday\".\n"
                     "Stay quiet by default: small talk, greetings, breaks, colleague side-talk (e.g. asking the user to travel, meet someone or do a task), or nothing useful = reply exactly NONE. Never repeat or rephrase a card already shown. "
                     "Ignore notes that are about a different customer or meeting. Refer to people by name or they/them, never he/she. "
                     + ("A coaching card was shown less than 45 s ago, so ask and missing are not allowed now. " if quiet else "")
                     # "why" first: the model checks the rule for its card type before committing to one
                     + f"Otherwise reply with one JSON object only: {{\"why\": \"which rule above this meets and why, one short sentence\", "
                     f"\"type\": \"answer|heads-up|missing|ask|follow-up\", \"about\": \"the line you react to, "
                     f"shortened, or empty\", \"text\": \"...\", \"notes\": [note numbers used]}}. Write about and text in {'Simplified Chinese' if self.show == 'zh' else 'English'}."},
                    {"role": "user", "content": f"Meeting time so far: {int(time.time() - t['t0']) // 60} min\n\nConversation:\n{convo}\n\n"
                     f"Cards already shown:\n{chr(10).join(t['cards']) or 'none'}\n\n"
                     f"Meeting plan: {plan['title'] or 'none'}\nAgenda (must-cover points):\n" + "\n".join(f"- {a}" for a in t["agenda"])
                     + f"\n\nOpen action items from earlier meetings:\n{promises or 'none'}\n\nPrep notes:\n{notes or 'none'}"}], 300)
                m = re.search(r"\{.*\}", a or "", re.S)
                card = json.loads(m[0]) if m else {}
                if card.get("type") not in CARDS or str(card.get("text", "")).strip().upper() in ("", "NONE") or (quiet and card["type"] in COACH): continue
                bi = lambda s: {s[i:i + 2] for i in range(len(s) - 1)}  # character pairs: works for Chinese and English
                new = bi(str(card["text"]))
                if any(len(new & bi(c)) > 0.5 * max(1, min(len(new), len(bi(c)))) for c in t["shown"]): continue  # the model rephrases a card it already gave
                if card["type"] in COACH: t["last"] = time.time()
                t["shown"].append(str(card["text"]))
                t["cards"].append(f"{card['type']}: {card['text']}")
                await self.emit("suggestion", {"kind": card["type"], "q": card.get("about") or "", "a": card["text"],
                                               "sources": [{"title": docs[i - 1][0], "kind": "doc", "t": None}
                                                           for i in card.get("notes") or [] if isinstance(i, int) and 0 < i <= len(docs)]})
        except Exception as e: print("copilot card failed:", repr(e), flush=True)  # cards are best effort; logged so a bug never hides again
        finally: t["busy"] = False

    async def track_agenda(self):
        """Ticks Prep-page agenda topics off as the conversation covers them; the overlay shows done/now. At most every 15 s."""
        t = self.talk
        if not t["agenda"] or t["abusy"] or time.time() - t["alast"] < 15: return
        t["abusy"], t["alast"] = True, time.time()
        try:
            convo = "\n".join(text for _, _, text in list(t["lines"].values())[-80:])
            a = await asyncio.to_thread(llm, [{"role": "system", "content": "Numbered agenda topics for a meeting, and the conversation so far. "
                "A topic is done once any part of it was raised and got a real response: a question answered, a decision, a number or date agreed, "
                "or an explicit deferral such as \"we will send it after the meeting\". Merely naming it is not enough. Reply with one JSON object only: "
                '{"done": [numbers of topics discussed], "now": number of the topic being discussed in the last few lines, or null}'},
                {"role": "user", "content": "Agenda:\n" + "\n".join(f"{i + 1}. {x}" for i, x in enumerate(t["agenda"])) + f"\n\nConversation:\n{convo}"}], 100)
            r, n = json.loads(re.search(r"\{.*\}", a, re.S)[0]), len(t["agenda"])
            t["done"] = sorted(set(t["done"]) | {i - 1 for i in r.get("done") or [] if isinstance(i, int) and 0 < i <= n})  # never un-tick
            t["now"] = r["now"] - 1 if isinstance(r.get("now"), int) and 0 < r["now"] <= n else None
            await self.emit_agenda()
        except Exception: pass  # best effort, like the cards
        finally: t["abusy"] = False

    def emit_agenda(self):
        t = self.talk
        return self.emit("agenda", {"items": [{"text": x, "done": i in t["done"]} for i, x in enumerate(t["agenda"])], "now": t["now"]})

    async def final(self, d):
        self.seq += 1; self.last = ""
        text, turn, seq, loop = d.get("text", "").strip(), d.get("turn"), self.seq, asyncio.get_running_loop()
        if text:  # a revised line replaces its first version in place
            self.talk["lines"][(self.who, turn)] = (time.time() - self.talk["t0"], self.who, text)
            asyncio.create_task(self.copilot()); asyncio.create_task(self.track_agenda())
        if not self.needed(text): return

        def on_text(t):  # runs in the worker thread
            if seq == self.seq: asyncio.run_coroutine_threadsafe(self.emit("translation.partial", {"turn": turn, "text": t}), loop)
        try:
            t = await asyncio.to_thread(llm, self.prompt(text, False), 400, on_text)
            await self.emit("translation", {"turn": turn, "text": t})
        except Exception: pass  # a missed translation must not break live captions


@app.websocket("/live")
async def live(ws: WebSocket, token: str = "", source: str = "zh", target: str = "en", show: str = "en",
               who: str = "me", meeting: str = ""):
    """Client sends binary pcm16 16 kHz mono; gets MOSS transcript JSON events back, plus `translation` events
    into `show` (the reader's language) for lines spoken in the other language. One connection = one audio stream."""
    if not secrets.compare_digest(token, TOKEN) or source not in LANGS or target not in LANGS or show not in ("zh", "en"):
        await ws.close(1008); return
    if who not in ("me", "them") or (meeting and not ID.match(meeting)): await ws.close(1008); return
    await ws.accept()
    url = f"wss://api.mosi.cn/v1/realtime/interpret?model=moss-live-1.1&source={source}&target={target}&bidirectional=1"
    key = meeting or secrets.token_hex(8)
    talk = TALKS.setdefault(key, new_talk()); talk["n"] += 1  # mic + call streams share one conversation
    ready, tr = asyncio.Event(), Translator(ws, show, talk, "mic" if who == "me" else "call")
    if talk["agenda"]: await tr.emit_agenda()
    try:
        async with websockets.connect(url, additional_headers={"Authorization": f"Bearer {KEY}"}, max_size=None) as up:
            await up.send(json.dumps({"action": "attach_session"}))

            async def down():
                async for m in up:
                    if isinstance(m, bytes): continue  # translated speech audio, not needed
                    a = json.loads(m).get("action", "")
                    if a == "session_attached":
                        for x in ({"action": "media.mode", "binary_protocol": "tagged-v1"},
                                  {"action": "mic_state", "enabled": True},
                                  {"action": "media.configure", "input_audio": {"format": "pcm16"}}):
                            await up.send(json.dumps(x))
                    elif a == "media.configured": ready.set()
                    if a.startswith(("input.transcript", "session", "error", "media.configured")):
                        await ws.send_text(m)
                    # interpret mode gives no translated text, only speech, so we translate ourselves
                    if a == "input.transcript.updated": asyncio.create_task(tr.draft(json.loads(m)["data"].get("stable_text") or ""))
                    elif a in ("input.transcript.done", "input.transcript.revised"): asyncio.create_task(tr.final(json.loads(m)["data"]))

            async def upl():
                while True:
                    msg = await ws.receive()
                    if msg["type"] == "websocket.disconnect": break
                    if msg.get("bytes") and ready.is_set(): await up.send(b"\x00" + msg["bytes"])  # audio before ready is dropped
                await up.send(json.dumps({"action": "session.close"}))
                await asyncio.sleep(5)  # docs: wait up to 5 s for session.closed (usage receipt)

            # shortcut: no auto-reconnect at the 60-min MOSS limit; client reconnects, upgrade to session_id resume if it bites
            tasks = [asyncio.create_task(down()), asyncio.create_task(upl())]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in tasks: t.cancel()
    except Exception as e:
        try: await ws.send_text(json.dumps({"action": "error", "data": {"error": {"message": str(e)}}}))
        except Exception: pass
    finally:
        talk["n"] -= 1
        if not talk["n"]: TALKS.pop(key, None)
        try: await ws.close()
        except Exception: pass


@app.post("/diarize")
def diarize(bg: BackgroundTasks, file: UploadFile = File(...), keyterms: str = Form("[]"), title: str = Form(""),
            id: str = Form(""), names: str = Form("{}"), lang: str = Form("en"), x_token: str = Header("")):
    """Saves the recording, sends it to MOSS diarize, returns {id, ...diarized_json}, then adds it to the knowledge index."""
    auth(x_token)
    terms = json.loads(keyterms)
    if not (isinstance(terms, list) and len(terms) <= 20 and all(isinstance(t, str) and 0 < len(t) <= 30 for t in terms)):
        raise HTTPException(400, "keyterms: up to 20 strings of up to 30 characters")
    mid = id if ID.match(id) else time.strftime("%Y%m%d-%H%M%S")  # the app's meeting id, so both sides agree
    d = DATA / mid; d.mkdir(exist_ok=True)
    audio = d / ("audio" + (pathlib.Path(file.filename or "").suffix or ".webm"))
    with audio.open("wb") as f:
        while chunk := file.file.read(1 << 20): f.write(chunk)
    if audio.suffix != ".webm":  # imported mp3/m4a/wav/mp4...: shrink to the mono Opus WebM that MOSS already takes from live recordings
        webm = d / "audio.webm"
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(audio), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "32k", str(webm)],
                           capture_output=True, text=True)
        audio.unlink()
        if r.returncode: raise HTTPException(400, f"Could not read this file as audio: {r.stderr.strip()[-200:]}")
        audio = webm
    form ={"model": "moss-transcribe-diarize-pro", "response_format": "diarized_json"}
    if terms: form["keyterms"] = json.dumps(terms, ensure_ascii=False)
    # shortcut: sync call, MOSS caps files at 60 min; split or use async=true for longer meetings
    with audio.open("rb") as f:
        r = requests.post("https://api.mosi.cn/v1/audio/transcriptions", headers={"Authorization": f"Bearer {KEY}"},
                          data=form, files={"file": (audio.name, f)}, timeout=900)
    if r.status_code != 200: raise HTTPException(502, f"MOSS {r.status_code}: {r.text[:300]}")
    out = r.json(); out["id"] = mid; out["title"] = title or mid
    try: tidy(out.get("segments", []), terms)
    except Exception: pass  # the raw transcript is still good; the app offers "Tidy up" again
    out["voice_names"] = {}  # speakers recognised by voice from earlier meetings, e.g. {"S02": "Ray"}
    try:
        prints = voices.embed(audio, out.get("segments", [])); (d / "voices.json").write_text(json.dumps(prints))
        out["voice_names"] = voices.match(prints)
    except Exception: pass  # speakers stay S01, S02; the user can still name them
    given = {**out["voice_names"], **json.loads(names)}
    # notes right away (a few seconds): they name the meeting, and the app gets that name with the transcript; also indexes it for Ask
    try: out["title"] = make_notes(mid, out.get("segments", []), out["title"], given, "zh" if lang == "zh" else "en")["title"]
    except Exception: bg.add_task(index_meeting, mid, out.get("segments", []), out["title"], given)  # notes come when opened
    (d / "diarized.json").write_text(json.dumps(out, ensure_ascii=False))
    return out


def is_auto_title(title, mid=""):  # the app's placeholder ("Meeting 10/12/2026, 3:11:39 pm") or the bare id: fine to replace with a real name
    return not title or title == mid or title.startswith("Meeting ")


def tidy(segments, terms=()):
    """Adds s["tidy"]: the line made readable (fillers, stutters, punctuation, misheard names). s["text"] stays as MOSS heard it."""
    from concurrent.futures import ThreadPoolExecutor
    def batch(ss):
        lines = "\n".join(f"{i + 1}. [{s['speaker']}] {s['text']}" for i, s in enumerate(ss))
        out = json.loads(studio("tidy", {"count": str(len(ss)), "terms": ", ".join(terms) or "none", "lines": lines}))
        for s, t in zip(ss, out): s["tidy"] = t or s["text"]  # [] = the model lost count: this batch stays as heard
    def safe(ss):
        try: batch(ss)
        except Exception: pass
    with ThreadPoolExecutor(8) as ex: list(ex.map(safe, [segments[i:i + 40] for i in range(0, len(segments), 40)]))
    return segments


@app.post("/meetings/{mid}/transcript")
def meeting_transcript(mid: str, bg: BackgroundTasks, body: dict = Body(...), x_token: str = Header("")):
    """The app tidied an older meeting (tidy=true) or saved a line the user edited: store it and re-index for Ask."""
    auth(x_token)
    segs = body.get("segments")
    if not ID.match(mid) or not valid_segments(segs): raise HTTPException(400, "segments: up to 5000 lines of text")
    if body.get("tidy"): tidy(segs, [t for t in body.get("keyterms", []) if isinstance(t, str)][:20])
    save_segments(mid, segs)
    bg.add_task(index_meeting, mid, segs, str(body.get("title") or mid)[:120], body.get("names") if isinstance(body.get("names"), dict) else {})
    return {"segments": segs}


def valid_segments(segs):
    return (isinstance(segs, list) and len(segs) <= 5000
            and all(isinstance(s, dict) and isinstance(s.get("text"), str) and isinstance(s.get("tidy", ""), str)
                    and len(s["text"]) <= 4000 and len(s.get("tidy", "")) <= 4000 for s in segs))


def save_segments(mid, segs):  # meetings recorded before the server kept transcripts get one now, so notes can be remade later
    d = DATA / mid; d.mkdir(exist_ok=True); f = d / "diarized.json"
    out = json.loads(f.read_text()) if f.exists() else {"id": mid}
    out["segments"] = segs; f.write_text(json.dumps(out, ensure_ascii=False))


@app.delete("/meetings/{mid}")
def delete_meeting(mid: str, x_token: str = Header("")):
    """Forgets a meeting: Ask stops citing it, its open actions go. Voiceprints already learnt from it stay."""
    auth(x_token)
    if not ID.match(mid): raise HTTPException(400, "bad id")
    library.delete(f"m-{mid}"); shutil.rmtree(DATA / mid, ignore_errors=True)
    return {"ok": True}


@app.post("/meetings/{mid}/meta")
def meeting_meta(mid: str, bg: BackgroundTasks, meta: dict = Body(...), x_token: str = Header("")):
    """The app renamed the meeting or its speakers: keep search results in step, and learn the named speakers' voices."""
    auth(x_token)
    if not ID.match(mid): raise HTTPException(400, "bad id")
    keep = {k: meta[k] for k in ("title", "names") if k in meta}
    f = DATA / mid / "notes.json"
    if "title" in keep and f.exists(): n = json.loads(f.read_text()); n["title"] = str(keep["title"])[:120]; f.write_text(json.dumps(n, ensure_ascii=False))
    if isinstance(keep.get("names"), dict) and keep["names"]: bg.add_task(learn_voices, mid, keep["names"])
    d = DATA / mid / "diarized.json"
    if not d.exists(): return {"ok": False}  # a meeting the server never saw: it is indexed when the app sends its transcript
    old = json.loads((DATA / mid / "meta.json").read_text()) if (DATA / mid / "meta.json").exists() else {}
    m = {"title": str(keep.get("title") or old.get("title") or mid)[:120],
         "names": keep["names"] if isinstance(keep.get("names"), dict) else old.get("names", {})}
    bg.add_task(index_meeting, mid, json.loads(d.read_text())["segments"], m["title"], m["names"])  # the library shows the new names
    return {"ok": True}


def learn_voices(mid, names):
    d = DATA / mid
    try:
        if not (d / "voices.json").exists():  # meetings from before voiceprints: make them now, if the server kept the audio
            audio = next(d.glob("audio.*"), None)
            if not audio or not (d / "diarized.json").exists(): return
            (d / "voices.json").write_text(json.dumps(voices.embed(audio, json.loads((d / "diarized.json").read_text())["segments"])))
        voices.learn(json.loads((d / "voices.json").read_text()), names)
    except Exception: pass  # best effort: the name is saved either way


@app.get("/voices")
def voice_list(x_token: str = Header("")):
    auth(x_token); return {"names": voices.names()}


@app.post("/voices/forget")
def voice_forget(body: dict = Body(...), x_token: str = Header("")):
    auth(x_token); voices.forget(str(body.get("name", ""))); return {"names": voices.names()}


# --- after the meeting: notes, minutes email, open actions; before the next one: prep plan + brief --------------------

def notes_text(n):  # notes as one searchable chunk, so Ask can answer "what did we promise?"
    return "\n".join(["Meeting notes. Summary: " + " ".join(n.get("summary", []))]
                     + ["Decision: " + d["text"] for d in n.get("decisions", [])]
                     + [f"Action item: {a['text']} (owner: {a.get('owner') or 'not set'}, due: {a.get('due') or 'not set'}, "
                        f"{'done' if a.get('done') else 'open'})" for a in n.get("actions", [])])


def index_meeting(mid, segs, title, names):
    """The meeting as one library document: a title line, the notes, then one transcript line each as [speaker m:ss] text,
    speakers by name where the user named them (Ask's sources read the time back from these lines)."""
    (DATA / mid).mkdir(exist_ok=True); (DATA / mid / "meta.json").write_text(json.dumps({"title": title, "names": names}, ensure_ascii=False))
    f = DATA / mid / "notes.json"
    lines = [f"Meeting: {title} ({when_of(mid) or mid})"] + ([notes_text(json.loads(f.read_text()))] if f.exists() else [])
    lines += [f"[{names.get(s['speaker'], s['speaker'])} {int(s['start']) // 60}:{int(s['start']) % 60:02d}] {s.get('tidy') or s['text']}" for s in segs]
    library.put(f"m-{mid}", title, "\n".join(lines))




def make_notes(mid, segs, title, names, lang="en"):
    # unnamed speakers become "?" so the model has no code like S01 to copy into the minutes
    convo = "\n".join(f"[{int(x['start']) // 60}:{int(x['start']) % 60:02d} {names.get(x['speaker'], '?')}] {x.get('tidy') or x['text']}" for x in segs)
    if len("".join(x["text"] for x in segs).strip()) < 15:  # (almost) nothing was said: say so instead of letting the model invent a meeting
        n = clean_notes({"title": title, "gist": "Nothing was said in this recording." if lang != "zh" else "这段录音里没有人说话。"})
        (DATA / mid).mkdir(exist_ok=True); (DATA / mid / "notes.json").write_text(json.dumps(n, ensure_ascii=False))
        return n
    n = json.loads(studio("notes", {"title": title, "language": "Simplified Chinese" if lang == "zh" else "English", "transcript": convo}))
    name = n.pop("name", "")
    if is_auto_title(title, mid) and name: n["title"] = title = name  # name it, unless the user already did
    (DATA / mid).mkdir(exist_ok=True); (DATA / mid / "notes.json").write_text(json.dumps(n, ensure_ascii=False))
    index_meeting(mid, segs, title, names)
    return n


@app.post("/meetings/{mid}/notes")
def meeting_notes(mid: str, bg: BackgroundTasks, body: dict = Body(...), x_token: str = Header("")):
    """{notes} saves the user's edits; otherwise returns the notes, writing them first if there are none yet (or regen=true).
    The app sends {segments, title, names} so meetings the server never saw still work."""
    auth(x_token)
    if not ID.match(mid): raise HTTPException(400, "bad id")
    f, names = DATA / mid / "notes.json", body.get("names") if isinstance(body.get("names"), dict) else {}
    title = str(body.get("title") or mid)[:120]
    if isinstance(body.get("notes"), dict):
        n = clean_notes(body["notes"]); (DATA / mid).mkdir(exist_ok=True); f.write_text(json.dumps(n, ensure_ascii=False))
        d = DATA / mid / "diarized.json"
        if d.exists(): bg.add_task(index_meeting, mid, json.loads(d.read_text())["segments"], n["title"] or title, names)
        return n
    if f.exists() and not body.get("regen"): return json.loads(f.read_text())
    segs = body.get("segments")
    if not valid_segments(segs): raise HTTPException(400, "segments: up to 5000 lines of text")
    save_segments(mid, segs)
    try: return make_notes(mid, segs, title, names, "zh" if body.get("lang") == "zh" else "en")
    except Exception as e: raise HTTPException(502, f"could not write notes: {e}")


def open_actions():
    out = []
    for f in sorted(DATA.glob("*/notes.json"), reverse=True):  # newest meeting first
        n = json.loads(f.read_text())
        out += [{**a, "meeting": f.parent.name, "when": when_of(f.parent.name), "title": n.get("title", "")} for a in n.get("actions", []) if not a.get("done")]
    return out


@app.get("/actions")
def actions(x_token: str = Header("")):
    auth(x_token); return open_actions()


@app.post("/actions/done")
def action_done(body: dict = Body(...), x_token: str = Header("")):
    auth(x_token)
    mid, aid = str(body.get("meeting", "")), str(body.get("id", ""))
    f = DATA / mid / "notes.json"
    if not ID.match(mid) or not f.exists(): raise HTTPException(404, "no such meeting")
    n = json.loads(f.read_text())
    for a in n["actions"]:
        if a["id"] == aid: a["done"] = bool(body.get("done", True))
    f.write_text(json.dumps(n, ensure_ascii=False))
    return {"ok": True}


@app.post("/rewrite")
def rewrite(body: dict = Body(...), x_token: str = Header("")):
    """The "tell it what to change" box: apply one instruction to a draft and return the whole new draft."""
    auth(x_token)
    text, ask = str(body.get("text", ""))[:20000], str(body.get("instruction", "")).strip()[:1000]
    if not text or not ask: raise HTTPException(400, "text and instruction needed")
    return {"text": studio("draft", {"instruction": ask, "text": text})}


PLAN = HERE / "data" / "plan.json"  # shortcut: one plan = the next meeting; keep a list per meeting once people prep several ahead




def read_plan():
    p = json.loads(PLAN.read_text()) if PLAN.exists() else {}
    agenda = p.get("agenda", [])
    return {"title": p.get("title", ""), "agenda": agenda, "brief": clean_brief(p.get("brief"), len(agenda))}


@app.get("/plan")
def get_plan(x_token: str = Header("")):
    auth(x_token); return read_plan()


@app.post("/plan")
def save_plan(body: dict = Body(...), x_token: str = Header("")):
    auth(x_token)
    agenda = [str(a).strip()[:200] for a in body.get("agenda", []) if str(a).strip()][:15] if isinstance(body.get("agenda"), list) else []
    old = read_plan()
    # the brief's hints line up with the agenda topics, so a changed agenda drops the brief until it is made again
    p = {"title": str(body.get("title", "")).strip()[:120], "agenda": agenda, "brief": old["brief"] if agenda == old["agenda"] else {}}
    PLAN.write_text(json.dumps(p, ensure_ascii=False))
    return p


@app.post("/plan/brief")
def plan_brief(x_token: str = Header("")):
    """A glanceable brief for the saved plan, from the docs, past meetings and open promises."""
    auth(x_token)
    p = read_plan()
    if not p["title"] and not p["agenda"]: raise HTTPException(400, "add a meeting name or agenda first")
    acts = "\n".join(f"- {a['text']} (owner: {a['owner'] or 'not set'}, due: {a['due'] or 'not set'}, from the meeting on {a['when']})" for a in open_actions()[:40])
    # the Prep Brief workflow searches the library for the title + agenda itself
    p["brief"] = json.loads(studio("brief", {"title": p["title"] or "untitled", "agenda": "\n".join(f"{i + 1}. {a}" for i, a in enumerate(p["agenda"])) or "none",
                                             "topics": str(len(p["agenda"])), "actions": acts or "none"}))
    PLAN.write_text(json.dumps(p, ensure_ascii=False))
    return p


# --- knowledge: prep docs ------------------------------------------------------------------------------------

def _index_doc(did, path, title):
    """Text out of the file (kept here for the live cards), then into the library; RAGFlow reports progress after that."""
    try:
        text = library.read_file(path)
        (DOCS / f"{did}.txt").write_text(text); (DOCS / f"{did}.json").write_text(json.dumps({"title": title}, ensure_ascii=False))
        library.put(did, title, text)
        indexing.pop(did, None)
    except Exception as e:
        indexing[did] = f"error: {e}"


@app.post("/docs")
def add_doc(bg: BackgroundTasks, file: UploadFile = File(...), x_token: str = Header("")):
    auth(x_token)
    name = pathlib.Path(file.filename or "doc").name
    ext = pathlib.Path(name).suffix.lower()
    if ext not in (".pdf", ".docx", ".pptx", ".txt", ".md", ".csv"):
        raise HTTPException(400, "Use PDF, Word (.docx), PowerPoint (.pptx), text or markdown")
    did = "d-" + secrets.token_hex(6); path = DOCS / f"{did}{ext}"
    size = 0
    with path.open("wb") as f:
        while chunk := file.file.read(1 << 20):
            size += len(chunk)
            if size > 50 << 20: f.close(); path.unlink(); raise HTTPException(413, "File over 50 MB")
            f.write(chunk)
    indexing[did] = "indexing"
    bg.add_task(_index_doc, did, path, name)
    return {"id": did, "title": name, "status": "indexing"}


@app.get("/docs")
def list_docs(x_token: str = Header("")):
    auth(x_token)
    busy = [{"id": k, "title": next((json.loads(p.read_text())["title"] for p in DOCS.glob(f"{k}.json")), k), "status": v} for k, v in indexing.items()]
    try: lib = [d for d in library.docs() if d["id"] not in indexing]
    except Exception as e: raise HTTPException(502, f"library unreachable: {e}")
    return busy + lib


@app.delete("/docs/{did}")
def delete_doc(did: str, x_token: str = Header("")):
    auth(x_token)
    if not ID.match(did) or not did.startswith("d-"): raise HTTPException(400, "bad id")
    library.delete(did); indexing.pop(did, None)
    for p in DOCS.glob(f"{did}.*"): p.unlink()
    return {"ok": True}


# --- ask: chat over docs + meetings --------------------------------------------------------------------------

@app.post("/ask")
def ask(body: dict = Body(...), x_token: str = Header("")):
    """{q, history:[{role, content}]} -> {answer, sources}. Sources are numbered as cited in the answer."""
    auth(x_token)
    q = str(body.get("q", "")).strip()[:2000]
    if not q: raise HTTPException(400, "empty question")
    history = "\n".join(f"{m['role']}: {str(m.get('content'))[:2000]}" for m in body.get("history", [])[-6:] if m.get("role") in ("user", "assistant"))

    def run():  # the Ask Library workflow: translate the question, search the library, number the sources, answer with citations
        return json.loads(studio("ask", {"question": q, "history": history or "none"}, timeout=180))
    if not body.get("stream"): return run()

    def lines():  # NDJSON as the app expects: {"sources"}, then {"done": answer} or {"error"}; Studio sends the answer in one piece
        try: r = run()
        except Exception as e: yield json.dumps({"error": str(e)}) + "\n"; return
        yield json.dumps({"sources": r["sources"]}, ensure_ascii=False) + "\n"
        yield json.dumps({"done": r["answer"]}, ensure_ascii=False) + "\n"
    return StreamingResponse(lines(), media_type="application/x-ndjson")
