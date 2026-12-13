"""Dry run of the live demo: streams out/live.wav into /live at real time as a Chinese reader and prints, with timestamps,
every final line, its translation, each copilot card and agenda tick. Run on the server: ../.venv/bin/python check_live.py out/live.wav"""
import asyncio, json, os, subprocess, sys, time

import websockets

env = dict(l.split("=", 1) for l in open(os.path.join(os.path.dirname(__file__), "..", ".env")).read().split() if "=" in l)
pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", sys.argv[1], "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout


async def main():
    cards, t0 = [], time.time()
    url = f"ws://127.0.0.1:8620/live?token={env['APP_TOKEN']}&source=zh&target=en&show=zh&who=me&meeting=check{int(t0)}"
    async with websockets.connect(url) as ws:
        async def send():
            await asyncio.sleep(1.5)  # MOSS needs a moment to attach; the app also starts the audio only once it is ready
            for i in range(0, len(pcm), 3200): await ws.send(pcm[i:i + 3200]); await asyncio.sleep(0.1)
            await asyncio.sleep(12); await ws.close()
        task = asyncio.create_task(send())
        try:
            async for m in ws:
                d = json.loads(m); a, x = d["action"], d.get("data") or {}
                at = f"{time.time() - t0 - 1.5:6.1f}"
                if a == "input.transcript.done": print(at, "LINE ", x.get("text"), flush=True)
                elif a == "translation": print(at, "  zh ", x.get("text"), flush=True)
                elif a == "suggestion": cards.append(x["kind"]); print(at, "CARD ", x["kind"], "|", x.get("q"), "|", x.get("a"), flush=True)
                elif a == "agenda": print(at, "AGENDA", [i["done"] for i in x["items"]], "now", x.get("now"), flush=True)
                elif a == "error": print(at, "ERROR", x, flush=True)
        except websockets.ConnectionClosed: pass
        await task
    print("cards:", cards)
    assert {"answer", "heads-up", "follow-up"} <= set(cards), "a planted card did not fire"

asyncio.run(main())
