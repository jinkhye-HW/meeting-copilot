"""Remembering voices: name a speaker once, and later meetings put that name on their voice automatically.
ReDimNet2+ (2026, Apache-2.0, models/redimnet2) makes one 192-number voiceprint per speaker, on the CPU.
Voiceprints are biometric data: they stay in data/voiceprints.json on this server, and the user can delete any of them (Settings)."""
import json, pathlib, subprocess, sys, threading

import numpy as np

HERE = pathlib.Path(__file__).parent
PRINTS = HERE / "data" / "voiceprints.json"  # {name: {"v": [192 floats, unit length], "n": meetings it was learned from}}
# shortcut: 0.6 from one test pair (same person in two meetings 0.93, different people 0.32-0.43); tune once there are more meetings
MATCH, MIN_SEC, MAX_SEC = 0.6, 4, 20
_lock, _enc = threading.Lock(), None


def _model():
    global _enc
    if _enc is None:  # loaded on first use: torch costs ~0.5 GB of RAM, only meetings with audio need it
        import torch
        sys.path.insert(0, str(HERE / "models" / "redimnet2"))
        from asv.models.redimnet2_vendor.redimnet2 import ReDimNet2Wrap
        torch.set_num_threads(3)
        # architecture from the original b6 release, weights from ReDimNet2+; both read with the safe tensor-only loader
        cfg = torch.load(HERE / "models" / "b6-vox2-ptn.pt", map_location="cpu", weights_only=True)["model_config"]
        sd = torch.load(HERE / "models" / "redimnet2" / "weights" / "pytorch_model_fsdp.bin", map_location="cpu", weights_only=True)
        enc = ReDimNet2Wrap(**cfg)
        enc.load_state_dict({k.removeprefix("_orig_mod.encoder.model."): v for k, v in sd.items() if k.startswith("_orig_mod.encoder.model.")})
        _enc = enc.eval()
    return _enc


def embed(audio, segments):
    """{speaker: voiceprint} for speakers with at least MIN_SEC of speech; their longest lines first, up to MAX_SEC."""
    import torch
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(audio), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True, timeout=300).stdout
    wave, out = np.frombuffer(raw, np.int16).astype(np.float32) / 32768, {}
    for spk in sorted({s["speaker"] for s in segments}):
        lines = sorted((s for s in segments if s["speaker"] == spk), key=lambda s: s["start"] - s["end"])
        clip = np.concatenate([wave[int(s["start"] * 16000):int(s["end"] * 16000)] for s in lines] or [np.zeros(0, np.float32)])[:MAX_SEC * 16000]
        if len(clip) < MIN_SEC * 16000: continue  # too little speech for a reliable voiceprint
        with _lock, torch.no_grad():
            m = _model(); v = m(m.spec(torch.from_numpy(clip.copy())[None]))[0].numpy()
        out[spk] = (v / np.linalg.norm(v)).tolist()
    return out


def _load(): return json.loads(PRINTS.read_text()) if PRINTS.exists() else {}


def match(prints):
    """{speaker: name} for speakers whose voice matches a saved voiceprint; each name used at most once per meeting, best match first."""
    known = _load()
    pairs = sorted(((float(np.dot(v, k["v"])), spk, name) for spk, v in prints.items() for name, k in known.items()), reverse=True)
    out, used = {}, set()
    for score, spk, name in pairs:
        if score >= MATCH and spk not in out and name not in used: out[spk] = name; used.add(name)
    return out


def learn(prints, names):
    """The user named speakers: fold each voice into that name's voiceprint (running mean over meetings)."""
    known = _load()
    for spk, name in names.items():
        name = str(name).strip()[:60]
        if spk not in prints or not name: continue
        k = known.get(name, {"v": [0.0] * len(prints[spk]), "n": 0})
        v = np.asarray(k["v"]) * k["n"] + np.asarray(prints[spk]); v /= np.linalg.norm(v)
        known[name] = {"v": v.tolist(), "n": k["n"] + 1}
    PRINTS.write_text(json.dumps(known))


def names(): return sorted(_load())


def forget(name):
    known = _load(); known.pop(name, None); PRINTS.write_text(json.dumps(known))


if __name__ == "__main__":  # self-check: two meetings with the same two people should match one speaker strongly
    a, b = (HERE / "data" / "meetings" / m for m in sys.argv[1:3])
    pa = embed(a / "audio.webm", json.loads((a / "diarized.json").read_text())["segments"])
    pb = embed(b / "audio.webm", json.loads((b / "diarized.json").read_text())["segments"])
    for x in pa:
        for y in pb: print(x, y, round(float(np.dot(pa[x], pb[y])), 3))
    assert max(float(np.dot(pa[x], pb[y])) for x in pa for y in pb) > MATCH, "no speaker matched across the two meetings"
    print("ok")
