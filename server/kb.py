"""Knowledge index: prep docs + meeting transcripts, embedded with the server's bge-m3 (TEI on localhost:8088).
One JSON file per source in data/index/; everything is loaded into one in-memory matrix for search.
shortcut: brute-force cosine over all chunks in RAM (fine to ~100k chunks); move to a vector DB beyond that."""
import base64, json, pathlib, re, threading

import numpy as np
import requests

INDEX = pathlib.Path(__file__).parent / "data" / "index"; INDEX.mkdir(parents=True, exist_ok=True)
TEI = "http://127.0.0.1:8088/embed"
_lock = threading.Lock()
_sources, _rows, _mat = {}, [], np.zeros((0, 1024), np.float16)  # sid -> source; rows[i] = (sid, chunk index)


def embed(texts):
    out = []
    for i in range(0, len(texts), 4):  # TEI here allows 2048 tokens per batch
        r = requests.post(TEI, json={"inputs": texts[i:i + 4], "truncate": True}, timeout=120); r.raise_for_status()
        out += r.json()
    return np.asarray(out, np.float16)


def _rebuild():
    global _rows, _mat
    rows, vecs = [], []
    for sid, s in _sources.items():
        rows += [(sid, i) for i in range(len(s["chunks"]))]; vecs.append(s["_vecs"])
    _rows, _mat = rows, (np.vstack(vecs) if vecs else np.zeros((0, 1024), np.float16))


def load():
    with _lock:
        for f in INDEX.glob("*.json"):
            s = json.loads(f.read_text())
            s["_vecs"] = np.frombuffer(base64.b64decode(s.pop("vecs")), np.float16).reshape(-1, 1024)
            _sources[s["id"]] = s
        _rebuild()


def put(source, chunks):
    """source: {id, kind: doc|meeting, title, ...}; chunks: [{text, t?}]. Replaces any earlier version."""
    vecs = embed([c["text"] for c in chunks]) if chunks else np.zeros((0, 1024), np.float16)
    s = {**source, "chunks": chunks}
    (INDEX / f"{source['id']}.json").write_text(json.dumps({**s, "vecs": base64.b64encode(vecs.tobytes()).decode()}, ensure_ascii=False))
    with _lock:
        _sources[source["id"]] = {**s, "_vecs": vecs}; _rebuild()


def update(sid, **meta):
    with _lock:
        s = _sources.get(sid)
        if not s: return False
        s.update(meta)
        f = INDEX / f"{sid}.json"; d = json.loads(f.read_text()); d.update(meta); f.write_text(json.dumps(d, ensure_ascii=False))
    return True


def delete(sid):
    with _lock:
        _sources.pop(sid, None); (INDEX / f"{sid}.json").unlink(missing_ok=True); _rebuild()


def sources(kind=None):
    return [{k: v for k, v in s.items() if k not in ("chunks", "_vecs")} | {"chunks": len(s["chunks"])}
            for s in _sources.values() if kind in (None, s["kind"])]


def _terms(q):  # latin words and Chinese bigrams, for an exact-wording boost
    han = re.findall(r"[一-鿿]+", q)
    return {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", q)} | {h[i:i + 2] for h in han for i in range(len(h) - 1)}


def search(q, k=6, kind=None, also=()):
    """also: the same question in other words/languages (e.g. a translation); a chunk scores by its best match."""
    qs = [q, *[a for a in also if a]]
    qv = embed(qs).astype(np.float32)
    with _lock:
        if not _rows: return []
        sims = (_mat.astype(np.float32) @ qv.T).max(axis=1)
        terms = set().union(*map(_terms, qs))
        if terms:  # "which meeting said X" often quotes the words: reward chunks that contain them
            sims += 0.15 * np.array([sum(t in _sources[s]["chunks"][i]["text"].lower() for t in terms) / len(terms) for s, i in _rows])
        hits = []
        for j in np.argsort(-sims):
            sid, i = _rows[j]; s = _sources[sid]
            if kind and s["kind"] != kind: continue
            c = s["chunks"][i]
            text, t = c["text"], c.get("t")
            if s["kind"] == "meeting":  # point at the line that best matches the question, not the chunk start
                best = -1
                for line in text.split("\n"):
                    m = re.match(r"\[\S+ (\d+):(\d\d)\]", line)
                    score = sum(w in line.lower() for w in terms)
                    if m and score > best: best, t = score, int(m[1]) * 60 + int(m[2])
            for spk, name in (s.get("names") or {}).items(): text = text.replace(f"[{spk} ", f"[{name} ")
            hits.append({"source": sid, "kind": s["kind"], "title": s.get("title", sid), "t": t, "text": text, "score": round(float(sims[j]), 3)})
            if len(hits) == k: break
        return hits


# --- turning things into chunks -------------------------------------------------------------------------------

def chunk_text(text, size=600, overlap=100):
    text = re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()
    out, i = [], 0
    while i < len(text):
        j = min(len(text), i + size)
        if j < len(text):  # end on a sentence or line break if one is near
            cut = max(text.rfind(p, i + size // 2, j) for p in ("\n", "。", ". ", "？", "! ", "；"))
            if cut > 0: j = cut + 1
        out.append({"text": text[i:j].strip()}); i = j if j >= len(text) else max(j - overlap, i + 1)
    return [c for c in out if c["text"]]


def chunk_meeting(segments, size=400):
    """Consecutive segments grouped to ~size chars, each line tagged [S01 2:43]; t = start time of the chunk."""
    out, cur, t = [], [], None
    for s in segments:
        if t is None: t = s["start"]
        cur.append(f"[{s['speaker']} {int(s['start'] // 60)}:{int(s['start'] % 60):02d}] {s['text']}")
        if sum(map(len, cur)) >= size: out.append({"text": "\n".join(cur), "t": t}); cur, t = [], None
    if cur: out.append({"text": "\n".join(cur), "t": t})
    return out


def read_file(path):
    p = pathlib.Path(path); ext = p.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        return "\n\n".join(pg.extract_text() or "" for pg in PdfReader(p).pages)
    if ext == ".docx":
        import docx
        return "\n".join(par.text for par in docx.Document(p).paragraphs)
    if ext == ".pptx":
        from pptx import Presentation
        return "\n\n".join("\n".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame) for sl in Presentation(p).slides)
    if ext in (".txt", ".md", ".csv"):
        return p.read_text(errors="replace")
    raise ValueError(f"unsupported file type {ext}: use PDF, Word, PowerPoint, text or markdown")
