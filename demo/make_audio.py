"""Synthesises the demo meetings from script.py: one edge-tts clip per line, then made messy like a real meeting room
(talk-over, a far speaker who sounds dull and echoey, room tone, uneven levels).
Run on the server: /opt/meeting-copilot/.venv/bin/python make_audio.py out/   -> out/<key>.wav + out/<key>.json (timeline)"""
import os, asyncio, hashlib, json, pathlib, subprocess, sys

import edge_tts
import numpy as np

import script

SR = 16000
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "out"); OUT.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)  # fixed seed: the same script always gives the same audio


async def tts(text, who, path):
    _, _, voice, rate, _ = script.PEOPLE[who]
    if not path.exists(): await edge_tts.Communicate(text, voice, rate=rate).save(str(path))


def load(path):  # mp3 -> float32 mono 16 kHz
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def room(x, far):
    """Small-room reverb (decaying noise impulse); a far talker also loses highs and level."""
    rt = 0.35 if far else 0.12
    n = int(SR * rt); ir = rng.standard_normal(n) * np.exp(-6.9 * np.arange(n) / n); ir[0] = 1 / (0.35 if far else 0.15)
    y = np.convolve(x, ir / np.abs(ir).sum() * 4)[:len(x) + n]
    if far:  # one-pole low-pass ~2.5 kHz, -7 dB
        a = np.exp(-2 * np.pi * 2500 / SR); z = np.empty_like(y); acc = 0.0
        for i, v in enumerate(y): acc = (1 - a) * v + a * acc; z[i] = acc
        y = z * 0.45
    return y


async def build(key, title, lines):
    clips = OUT / "clips"; clips.mkdir(exist_ok=True)
    paths = [clips / (hashlib.sha1(f"{w}|{script.PEOPLE[w][2:4]}|{t}".encode()).hexdigest()[:12] + ".mp3") for w, t, _ in lines]  # cache by text + voice
    await asyncio.gather(*(tts(t, w, p) for (w, t, _), p in zip(lines, paths)))
    parts, t, timeline = [], 0.8, []
    for (who, text, gap), p in zip(lines, paths):
        x = room(load(p), script.PEOPLE[who][4]) * rng.uniform(0.8, 1.1)  # uneven levels between people and lines
        start = max(0.0, t + gap)
        parts.append((int(start * SR), x)); end = start + len(x) / SR
        timeline.append({"who": who, "start": round(start, 2), "end": round(end, 2), "text": text})
        t = end
    mix = np.zeros(int((t + 1.5) * SR), np.float32)
    for s, x in parts: mix[s:s + len(x)] += x[:len(mix) - s]
    brown = np.cumsum(rng.standard_normal(len(mix))); brown -= np.convolve(brown, np.ones(4000) / 4000, "same")  # rumble, no drift
    hiss = brown / np.abs(brown).max() * 0.006 + rng.standard_normal(len(mix)) * 0.002  # room tone + hiss (drawn either way: same random numbers after)
    if not os.environ.get("CLEAN"): mix += hiss  # CLEAN=1: same meeting, same timing, no hiss - the video's soundtrack (the app hears the messy one)
    mix = mix / np.abs(mix).max() * 0.89
    wav = OUT / f"{key}.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", str(wav)], input=mix.tobytes(), check=True)
    people = {w: {"name": script.PEOPLE[w][0], "org": script.PEOPLE[w][1]} for w in dict.fromkeys(l[0] for l in lines)}
    (OUT / f"{key}.json").write_text(json.dumps({"title": title, "duration": round(len(mix) / SR, 2), "people": people, "lines": timeline}, ensure_ascii=False, indent=1))
    print(f"{key}: {len(mix) / SR:.0f} s, {len(lines)} lines -> {wav}")


async def main():
    for key, (title, _, lines) in {"discovery": script.DISCOVERY, "internal": script.INTERNAL, "live": script.LIVE}.items():
        await build(key, title, lines)

asyncio.run(main())
