"""Self-check: stream an audio file into /live at real time and print the captions.
Run: .venv/bin/python test_live.py <audio file> [seconds]"""
import asyncio, json, os, subprocess, sys

import websockets

src, secs = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 40
token = dict(l.split("=", 1) for l in open(os.path.join(os.path.dirname(__file__), ".env")).read().split() if "=" in l)["APP_TOKEN"]
pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-t", str(secs), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                     capture_output=True, check=True).stdout


async def main():
    events = []
    async with websockets.connect(f"ws://127.0.0.1:8620/live?token={token}&source=zh&target=en&show=en") as ws:
        async def send():
            for i in range(0, len(pcm), 3200):  # 100 ms chunks
                await ws.send(pcm[i:i + 3200]); await asyncio.sleep(0.1)
            await asyncio.sleep(4); await ws.close()
        t = asyncio.create_task(send())
        try:
            async for m in ws:
                d = json.loads(m); events.append(d["action"])
                if d["action"].endswith(".done") or d["action"] == "translation" or d["action"].startswith(("session", "error", "media")):
                    print(d["action"], json.dumps(d.get("data"), ensure_ascii=False)[:200], flush=True)
        except websockets.ConnectionClosed: pass
        await t
    assert "input.transcript.done" in events, "no confirmed transcript came back"
    assert "translation" in events, "no translation came back"
    assert "translation.partial" in events, "translation did not stream"
    print("OK", {a: events.count(a) for a in set(events)})

import app  # noqa: E402  language check used to skip needless translations
assert app.is_zh("明天一早九点的飞机") and app.is_zh("我们用 openJiuwen 做 demo，好吗？")
assert not app.is_zh("Can we deploy on-prem?") and not app.is_zh("Can we deploy on-prem? 好")  # mostly English
asyncio.run(main())
