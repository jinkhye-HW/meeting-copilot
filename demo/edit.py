"""Cuts the recordings into the submission video: out/meeting-copilot-demo.mp4 (1920x1080, 30 fps, Chinese voice-over + subtitles).
  python edit.py           needs out/{live,app,studio}.mp4 + .json from record.py, out/live.wav, and the voice-over in out/vo/ (made on the server, see vo())
Each scene = one or more ranges of a recording, the scene's narration line spoken over it (narration.py) and shown as a subtitle.
The meeting scenes keep the meeting's own audio (out/live.wav, aligned to the video), turned down while the narrator speaks."""
import json, pathlib, subprocess, sys, wave

import imageio_ffmpeg

from narration import SCENES, VOICE, RATE

HERE = pathlib.Path(__file__).parent.resolve(); OUT = HERE / "out"; SEG = OUT / "seg"; VO = OUT / "vo"
FF = imageio_ffmpeg.get_ffmpeg_exe()
FONT = "C\\:/Windows/Fonts/msyh.ttc"
APP = json.loads((OUT / "app.json").read_text())

# where the meeting's moments are in out/live.mp4 (seconds of video); set per take by looking at its frames
LIVE = json.loads((OUT / "live-cuts.json").read_text(encoding="utf-8"))

# scene -> ranges (source, start, end); a scene runs at least as long as its narration (+ the last frame held)
CUTS = {
    "intro": [("title", 0, 0)],
    "kb": [("app", APP["kb"] - 0.6, APP["prep"] - 0.2)],
    "prep": [("app", APP["prep"], APP["meeting"] - 0.2)],
    **{k: [("live", a, b)] for k, (a, b, _) in LIVE["scenes"].items()},
    "after": [("app", APP["meeting"], APP["notes"] - 0.2)],
    "notes": [("app", APP["notes"], APP["email"] + 3.5), ("app", APP["email_en"] - 9.5, APP["ask"] - 0.3)],
    "ask": [("app", APP["ask"] - 0.3, APP["cited"] + 5)],
    "studio": [("studio", 0, 22)],
    "outro": [("title", 0, 0)],
}
# a quick, gentle zoom on what the narrator is talking about: scene -> [(from s, to s, centre x, centre y, zoom)] in scene time, 1920x1080 frame
PILL, CARD, AGENDA = (960, 935), (960, 800), (1705, 340)
ZOOM = {
    "prep": [(0.8, 5.3, 1095, 820, 1.5)],                                       # the brief
    "live1": [(11.0, 15.5, *PILL, 1.6)],                                        # English speech, Chinese caption
    "card_answer": [(15.2, 22.0, *CARD, 1.6)], "card_followup": [(8.2, 14.0, *CARD, 1.6)], "card_peak": [(4.2, 11.0, *CARD, 1.6)],
    "card_price": [(10.2, 20.0, *CARD, 1.6)],
    "card_missing": [(7.6, 11.0, *CARD, 1.6), (11.5, 16.0, *AGENDA, 1.7)],     # the missing-point card (gone when the call ends), then the agenda
    "after": [(5.5, 11.5, 1500, 620, 1.5)],                                     # naming the two speakers
    "notes": [(19.6, 27.0, 1265, 700, 1.4)],                                    # the email after "改成英文"
    "ask": [(6.0, 12.0, 1100, 260, 1.6)],                                       # the answer with its citations
}


def zoompan(k):
    """zoompan filter for ZOOM[k]: eases in and out over 0.6 s, stays inside the frame"""
    zs = ZOOM.get(k)
    if not zs: return "null"
    ease = lambda a, b: f"(st(1,clip(min((it-{a})/0.6,({b}-it)/0.6),0,1))*ld(1)*(3-2*ld(1)))"
    z = "1" + "".join(f"+{z - 1}*{ease(a, b)}" for a, b, _, _, z in zs)
    pick = lambda i: "+".join(f"between(it,{a},{b})*{c[i]}" for a, b, *c in [(a, b, x, y) for a, b, x, y, _ in zs]) + f"+(1-({'+'.join(f'between(it,{a},{b})' for a, b, *_ in zs)}))*{(960, 540)[i]}"
    return (f"zoompan=z='{z}':x='clip(({pick(0)})-iw/zoom/2,0,iw-iw/zoom)':y='clip(({pick(1)})-ih/zoom/2,0,ih-ih/zoom)'"
            f":d=1:s=1920x1080:fps=30")


TITLE = {"intro": ("会议助手 Meeting Copilot", "基于 openJiuwen AgentStudio"), "outro": ("会议助手 Meeting Copilot", "会前准备 · 会中提醒 · 会后跟进")}


def run(*a): subprocess.run([FF, "-v", "error", "-y", *map(str, a)], check=True)


def dur(f):
    with wave.open(str(f)) as w: return w.getnframes() / w.getframerate()


def vo():
    """Narration wavs + word timings, made with edge-tts in the server's venv (this PC has no edge-tts) -> out/vo/<scene>.wav + <scene>.json
    The word timings (WordBoundary) let each subtitle line come up exactly when the narrator says it."""
    VO.mkdir(exist_ok=True)
    lines = json.dumps([[k, t] for k, t in SCENES], ensure_ascii=False)
    script = f"""
import asyncio, json, edge_tts, subprocess
async def main():
    for k, t in json.loads({lines!r}):
        audio, words = bytearray(), []
        async for ch in edge_tts.Communicate(t, {VOICE!r}, rate={RATE!r}, boundary="WordBoundary").stream():
            if ch["type"] == "audio": audio += ch["data"]
            elif ch["type"] == "WordBoundary": words.append([ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]])
        open(f"/tmp/vo-{{k}}.mp3", "wb").write(audio); json.dump(words, open(f"/tmp/vo-{{k}}.json", "w"), ensure_ascii=False)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"/tmp/vo-{{k}}.mp3", "-ar", "48000", "-ac", "2", f"/tmp/vo-{{k}}.wav"], check=True)
asyncio.run(main())
"""
    subprocess.run(["ssh", "ecs-jinkhye", "/opt/meeting-copilot/.venv/bin/python -"], input=script.encode(), check=True)
    subprocess.run(["scp", "-q", *[f"ecs-jinkhye:/tmp/vo-{k}.{x}" for k, _ in SCENES for x in ("wav", "json")], str(VO)], check=True)
    for k, _ in SCENES:
        for x in ("wav", "json"): (VO / f"vo-{k}.{x}").replace(VO / f"{k}.{x}")


def chunks(text, n=16):
    """Subtitle pieces shown one at a time: clauses cut after punctuation (never inside a word), joined up to about n characters."""
    out, cur = [], ""
    for part in [p for p in __import__("re").split(r"(?<=[，。：；？！、])", text) if p]:
        if cur and len(cur) + len(part) > n: out.append(cur); cur = ""
        cur += part
    return out + ([cur] if cur else [])


def timed(k, text):
    """[(piece, from s, to s)] in narration time: a piece shows from its first spoken word until the next piece starts;
    the last one stays 0.6 s after the narrator stops."""
    words, pos, at = json.loads((VO / f"{k}.json").read_text(encoding="utf-8")), 0, []
    for a, b, w in words:  # where each spoken word sits in the text
        i = text.find(w, pos)
        if i >= 0: at.append((i, a, b)); pos = i + len(w)
    pieces, out, c = chunks(text), [], 0
    for p in pieces:
        span = [x for x in at if c <= x[0] < c + len(p)]; c += len(p)
        out.append([p, span[0][1] if span else (out[-1][1] if out else 0), span[-1][2] if span else 0])
    for o in out: o[1] = max(0, o[1] - 0.08)  # up a moment before the word
    for i in range(len(out)): out[i][2] = out[i + 1][1] - 0.01 if i + 1 < len(out) else out[i][2] + 0.6  # never two at once
    return out


def scene(k, text):
    """One scene -> out/seg/<k>.mp4"""
    v, lead = dur(VO / f"{k}.wav"), LIVE["scenes"].get(k, [0, 0, 0.4])[2]  # meeting scenes: the narrator comes in when the card shows
    parts, total = [], 0
    for i, (src, a, b) in enumerate(CUTS[k]):
        last = i == len(CUTS[k]) - 1
        d = max(b - a, (lead + v + 1.0 - total) if last else 0) if src != "title" else lead + v + 1.6
        f = SEG / f"{k}-{i}.mp4"
        if src == "title":  # blurred, darkened meeting frame behind the name
            t1, t2 = TITLE[k]
            run("-ss", 40, "-i", OUT / "live.mp4", "-frames:v", 1, SEG / "bg.png")
            run("-loop", 1, "-t", d, "-i", SEG / "bg.png", "-vf",
                f"boxblur=20:2,eq=brightness=-0.32,drawtext=fontfile='{FONT}':text='{t1}':fontsize=76:fontcolor=white:x=(w-tw)/2:y=h/2-90,"
                f"drawtext=fontfile='{FONT}':text='{t2}':fontsize=38:fontcolor=0xC8CAD2:x=(w-tw)/2:y=h/2+20,fade=in:0:15,fade=out:st={d - 0.5}:d=0.5,fps=30,format=yuv420p",
                "-c:v", "libx264", "-crf", 18, "-an", f)
        else:  # past the recording's end the last frame is held
            run("-ss", a, "-t", d, "-i", OUT / f"{src}.mp4", "-vf", f"tpad=stop_mode=clone:stop_duration={d},fps=30,format=yuv420p",
                "-t", d, "-c:v", "libx264", "-crf", 18, "-an", f)
        parts.append((f, src, a, d)); total += d
    # video: the parts joined, subtitle while the narrator speaks
    # one line at a time at the very bottom, under the app's caption pill and cards
    subs = []
    for j, (c, a, b) in enumerate(timed(k, text)):
        f = SEG / f"{k}-sub{j}.txt"; f.write_text(c.rstrip("，、"), encoding="utf-8")
        subs.append(f"drawtext=fontfile='{FONT}':textfile='{f.as_posix().replace(':', chr(92) + ':')}':fontsize=40:fontcolor=white"
                    f":box=1:boxcolor=black@0.66:boxborderw=14:x=(w-tw)/2:y=h-th-22:enable='between(t,{lead + a:.2f},{lead + b:.2f})'")
    vin = sum([["-i", p[0]] for p in parts], [])
    vf = "".join(f"[{i}:v]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[c];[c]{zoompan(k)}," + ",".join(subs) + "[v]"
    # audio: narration; in meeting scenes over the meeting's own sound, turned down while the narrator talks
    ain, af, n = ["-i", VO / f"{k}.wav"], [f"[{len(parts)}:a]adelay={int(lead * 1000)}:all=1,apad[n]"], len(parts) + 1
    mix = ["[n]"]
    t = 0
    for f, src, a, d in parts:
        if src == "live":
            w = a - LIVE["offset"]  # meeting audio time at this video time
            ain += ["-ss", max(w, 0), "-t", d, "-i", OUT / "live-clean.wav"]  # same meeting as the app heard, minus the room hiss
            af.append(f"[{n}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={int((t + max(-w, 0)) * 1000)}:all=1,"
                      f"volume='if(between(t,{lead - t},{lead + v + 0.2 - t}),0.22,1)':eval=frame[m{n}]")
            mix.append(f"[m{n}]"); n += 1
        t += d
    af.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,atrim=0:{total}[a]")
    run(*vin, *ain, "-filter_complex", vf + ";" + ";".join(af), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", 18, "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", 48000, "-t", total, SEG / f"{k}.mp4")
    return total


def main():
    SEG.mkdir(exist_ok=True)
    if not all((VO / f"{k}.wav").exists() for k, _ in SCENES) or "--vo" in sys.argv: vo()
    total = 0
    for k, text in SCENES:
        d = scene(k, text); total += d; print(f"{k:14} {d:5.1f} s", flush=True)
    (SEG / "list.txt").write_text("".join(f"file '{(SEG / f'{k}.mp4').as_posix()}'\n" for k, _ in SCENES))
    run("-f", "concat", "-safe", 0, "-i", SEG / "list.txt", "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", 48000, OUT / "meeting-copilot-demo-v2.mp4")
    print(f"out/meeting-copilot-demo-v2.mp4  {total:.0f} s")


if __name__ == "__main__":
    main()
