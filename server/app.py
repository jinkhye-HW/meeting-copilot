"""Meeting Copilot backend: holds the keys, relays live audio to MOSS, runs diarize.
Run: .venv/bin/uvicorn app:app --host 127.0.0.1 --port 8620   (laptop reaches it over an SSH tunnel)"""
import asyncio, json, os, pathlib, secrets, time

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


def llm(messages, max_tokens=400):
    r = requests.post(f"{os.environ['MODELARTS_BASE_URL']}/chat/completions", timeout=60,
                      headers={"Authorization": f"Bearer {os.environ['MODELARTS_API_KEY']}"},
                      json={"model": os.environ.get("FAST_MODEL", "deepseek-v4.1-flash-1017"), "max_tokens": max_tokens,
                            "chat_template_kwargs": {"thinking": False}, "messages": messages})  # thinking off: ~1.7 s vs ~4 s
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


async def translate(ws, d):
    if not d.get("text", "").strip(): return
    try:
        t = await asyncio.to_thread(llm, [
            {"role": "system", "content": "Translate this spoken meeting line. Chinese -> English; any other language -> Simplified Chinese. "
                                          "Keep names and product terms. Output only the translation."},
            {"role": "user", "content": d["text"]}])
        await ws.send_text(json.dumps({"action": "translation", "data": {"turn": d.get("turn"), "text": t}}, ensure_ascii=False))
    except Exception: pass  # a missed translation must not break live captions


@app.websocket("/live")
async def live(ws: WebSocket, token: str = "", source: str = "zh", target: str = "en"):
    """Client sends binary pcm16 16 kHz mono; gets MOSS transcript JSON events back. One connection = one speaker stream."""
    if not secrets.compare_digest(token, TOKEN) or source not in LANGS or target not in LANGS:
        await ws.close(1008); return
    await ws.accept()
    url = f"wss://api.mosi.cn/v1/realtime/interpret?model=moss-live-1.1&source={source}&target={target}&bidirectional=1"
    ready = asyncio.Event()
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
                    if a in ("input.transcript.done", "input.transcript.revised"):  # interpret mode gives no translated text, only speech
                        asyncio.create_task(translate(ws, json.loads(m)["data"]))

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
