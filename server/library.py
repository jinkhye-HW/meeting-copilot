"""The library Ask searches: meetings and prep docs, one document each in a RAGFlow dataset that AgentStudio uses as the
knowledge base "Meeting Copilot Library" (studio_setup.py creates and links it). RAGFlow chunks and embeds (bge-m3); the
Studio workflows Ask Library and Prep Brief search it. Document names carry what a search hit needs to point back:
"m-<meeting id>__<title>.md" or "d-<doc id>__<file name>.md" (rules.source_of reads them).
Prep docs also keep their text here in data/docs/, because the live copilot cards read every doc whole."""
import json, os, pathlib, re

import requests

HERE = pathlib.Path(__file__).parent
DOCS = HERE / "data" / "docs"; DOCS.mkdir(parents=True, exist_ok=True)


def _api(method, path, **kw):
    r = requests.request(method, f"{os.environ['RAGFLOW_URL'].rstrip('/')}/api/v1/{path}", timeout=kw.pop("timeout", 120),
                         headers={"Authorization": f"Bearer {os.environ['RAGFLOW_API_KEY']}"}, **kw).json()
    if r.get("code") != 0: raise RuntimeError(f"RAGFlow {method} {path}: {r.get('message')}")
    return r.get("data")


def _ds():
    return json.loads((HERE / "data" / "studio.json").read_text())["library"]["dataset"]


def _all(keywords=""):
    out, page = [], 1
    while True:
        docs = _api("GET", f"datasets/{_ds()}/documents", params={"page": page, "page_size": 100, "keywords": keywords})["docs"]
        out += docs
        if len(docs) < 100: return out
        page += 1


def put(sid, title, text):
    """Replaces source `sid` (meeting "m-..." or doc "d-...") with `text`, then RAGFlow chunks and embeds it in the background."""
    delete(sid)
    safe = re.sub(r'[\\/:*?"<>|]+', " ", title).strip()[:100] or sid
    name = f"{sid}__{safe}.md"
    up = _api("POST", f"datasets/{_ds()}/documents", files={"file": (name, text.encode("utf-8"), "text/markdown")}, timeout=300)
    _api("POST", f"datasets/{_ds()}/chunks", json={"document_ids": [d["id"] for d in up]})


def delete(sid):
    ids = [d["id"] for d in _all(sid) if d["name"].startswith(sid + "__")]
    if ids: _api("DELETE", f"datasets/{_ds()}/documents", json={"ids": ids})


def docs():
    """Prep docs as the Knowledge page lists them: ready once RAGFlow has chunked and embedded them."""
    out = []
    for d in _all("d-"):
        if not d["name"].startswith("d-"): continue
        sid, _, title = re.sub(r"\.md$", "", d["name"]).partition("__")
        p = float(d.get("progress") or 0)  # this RAGFlow reports parsing as progress: 0-1 running, 1 done, < 0 failed
        status = "ready" if p >= 1 else f"error: {d.get('progress_msg') or 'could not read it'}"[:200] if p < 0 else "indexing"
        out.append({"id": sid, "title": title, "status": status, "chunks": d.get("chunk_count", 0)})
    return out


def doc_texts():
    """[(title, text)] of every prep doc, for the live copilot cards."""
    out = []
    for f in sorted(DOCS.glob("d-*.json")):
        t = DOCS / f"{f.stem}.txt"
        if t.exists(): out.append((json.loads(f.read_text())["title"], t.read_text(errors="replace")))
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
