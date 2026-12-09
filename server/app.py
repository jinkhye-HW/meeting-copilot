"""Meeting Copilot backend: holds the keys, relays live audio to MOSS, runs diarize.
Run: .venv/bin/uvicorn app:app --host 127.0.0.1 --port 8620   (laptop reaches it over an SSH tunnel)"""
import asyncio, json, os, pathlib, re, secrets, time

import requests, websockets
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile, WebSocket, Header

HERE = pathlib.Path(__file__).parent
for line in (HERE / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip())
KEY, TOKEN = os.environ["MOSS_API_KEY"], os.environ["APP_TOKEN"]
DATA = HERE / "data" / "meetings"; DATA.mkdir(parents=True, exist_ok=True)
LANGS = {"zh", "en", "ja", "ko", "de", "fr", "es", "ru", "it", "pt", "tr", "el", "id", "ms"}
app = FastAPI()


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


def is_zh(text):  # more Han characters than Latin words = Chinese (handles "我们用 openJiuwen 做 demo")
    return sum("一" <= c <= "鿿" for c in text) > len(re.findall(r"[A-Za-z]+", text))


class Translator:
    """Per live connection. While a sentence is spoken, translates its confirmed part every few characters
    (translation.partial); when it ends, streams the final translation (translation.partial ... then translation).
    `seq` goes up at every sentence end, so a late draft can never overwrite a newer line."""

    def __init__(self, ws, show): self.ws, self.show, self.seq, self.busy, self.last = ws, show, 0, False, ""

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

    async def final(self, d):
        self.seq += 1; self.last = ""
        text, turn, seq, loop = d.get("text", "").strip(), d.get("turn"), self.seq, asyncio.get_running_loop()
        if not self.needed(text): return

        def on_text(t):  # runs in the worker thread
            if seq == self.seq: asyncio.run_coroutine_threadsafe(self.emit("translation.partial", {"turn": turn, "text": t}), loop)
        try:
            t = await asyncio.to_thread(llm, self.prompt(text, False), 400, on_text)
            await self.emit("translation", {"turn": turn, "text": t})
        except Exception: pass  # a missed translation must not break live captions


@app.websocket("/live")
async def live(ws: WebSocket, token: str = "", source: str = "zh", target: str = "en", show: str = "en"):
    """Client sends binary pcm16 16 kHz mono; gets MOSS transcript JSON events back, plus `translation` events
    into `show` (the reader's language) for lines spoken in the other language. One connection = one audio stream."""
    if not secrets.compare_digest(token, TOKEN) or source not in LANGS or target not in LANGS or show not in ("zh", "en"):
        await ws.close(1008); return
    await ws.accept()
    url = f"wss://api.mosi.cn/v1/realtime/interpret?model=moss-live-1.1&source={source}&target={target}&bidirectional=1"
    ready, tr = asyncio.Event(), Translator(ws, show)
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
        try: await ws.close()
        except Exception: pass


@app.post("/diarize")
def diarize(file: UploadFile = File(...), keyterms: str = Form("[]"), title: str = Form(""), x_token: str = Header("")):
    """Saves the recording, sends it to MOSS diarize, returns {id, ...diarized_json}."""
    auth(x_token)
    terms = json.loads(keyterms)
    if not (isinstance(terms, list) and len(terms) <= 20 and all(isinstance(t, str) and 0 < len(t) <= 30 for t in terms)):
        raise HTTPException(400, "keyterms: up to 20 strings of up to 30 characters")
    mid = time.strftime("%Y%m%d-%H%M%S"); d = DATA / mid; d.mkdir()
    audio = d / ("audio" + (pathlib.Path(file.filename or "").suffix or ".webm"))
    with audio.open("wb") as f:
        while chunk := file.file.read(1 << 20): f.write(chunk)
    form = {"model": "moss-transcribe-diarize-pro", "response_format": "diarized_json"}
    if terms: form["keyterms"] = json.dumps(terms, ensure_ascii=False)
    # shortcut: sync call, MOSS caps files at 60 min; split or use async=true for longer meetings
    with audio.open("rb") as f:
        r = requests.post("https://api.mosi.cn/v1/audio/transcriptions", headers={"Authorization": f"Bearer {KEY}"},
                          data=form, files={"file": (audio.name, f)}, timeout=900)
    if r.status_code != 200: raise HTTPException(502, f"MOSS {r.status_code}: {r.text[:300]}")
    out = r.json(); out["id"] = mid; out["title"] = title or mid
    (d / "diarized.json").write_text(json.dumps(out, ensure_ascii=False))
    return out
