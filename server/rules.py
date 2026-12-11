"""Rules of the Meeting Copilot workflows: the Code nodes in AgentStudio run this very file (studio_setup.py joins it in
with an entry point), and app.py imports the same functions to check notes and briefs the app sends back.
The LLM writes; this code decides the shape, the limits and what is dropped. Run it to self-test: python rules.py"""
import json
import re


def mmss_to_s(v):
    m = re.match(r"^(\d+):(\d\d)$", str(v or "").strip())
    return int(m[1]) * 60 + int(m[2]) if m else (float(v) if isinstance(v, (int, float)) else None)


def parse_json(raw, kind="{"):
    """The model's reply as JSON: the first {...} (or [...]) in it, code fences and chatter around it ignored."""
    m = re.search(r"\{.*\}" if kind == "{" else r"\[.*\]", str(raw or ""), re.S)
    return json.loads(m[0]) if m else None


def clean_notes(n):
    """Notes from the model or the app, cut to the expected shape (both are untrusted)."""
    s = lambda v, k=500: str(v or "").strip()[:k]
    acts = [a for a in n.get("actions", []) if isinstance(a, dict) and s(a.get("text"))][:100] if isinstance(n.get("actions"), list) else []
    return {"title": s(n.get("title"), 120), "gist": s(n.get("gist"), 300),
            "summary": [s(x.get("text") if isinstance(x, dict) else x) for x in n.get("summary", [])
                        if s(x.get("text") if isinstance(x, dict) else x)][:8] if isinstance(n.get("summary"), list) else [],
            "decisions": [{"text": s(d.get("text")), "t": mmss_to_s(d.get("t"))} for d in n.get("decisions", [])
                          if isinstance(d, dict) and s(d.get("text"))][:50] if isinstance(n.get("decisions"), list) else [],
            "actions": [{"id": s(a.get("id"), 20) or f"a{i + 1}", "text": s(a.get("text")), "owner": s(a.get("owner"), 60),
                         "due": s(a.get("due"), 40), "t": mmss_to_s(a.get("t")), "done": bool(a.get("done"))} for i, a in enumerate(acts)],
            "minutes": s(n.get("minutes"), 20000)}


def clean_brief(b, n):
    """The brief is short and structured so it reads at a glance: a goal, one hint per agenda topic, up to 2 open items, up to 2 watch-outs."""
    if not isinstance(b, dict): return {}
    s = lambda v: str(v or "").strip()[:160]
    few = lambda v: [s(x) for x in v if s(x)][:2] if isinstance(v, list) else []
    hints = [s(x) for x in b.get("topics", [])] if isinstance(b.get("topics"), list) else []
    return {"goal": s(b.get("goal")), "topics": (hints + [""] * n)[:n], "open": few(b.get("open")), "watch": few(b.get("watch"))}


# --- Code-node entry points: main(args) -> outputs, all strings so Studio passes them on unchanged

def notes_node(args):
    """MC-W1: the model's notes JSON -> clean notes + the short meeting name it suggested."""
    n = parse_json(args.get("raw"))
    if not isinstance(n, dict): raise ValueError("the model did not return notes as JSON")
    return {"notes": json.dumps({**clean_notes({**n, "title": args.get("title")}), "name": str(n.get("name") or "").strip()[:80]},
                                ensure_ascii=False)}


def tidy_node(args):
    """MC-W2: exactly one tidied line per input line, or [] (the app then keeps the batch as heard)."""
    out, count = parse_json(args.get("raw"), "["), int(args.get("count") or 0)
    if not (isinstance(out, list) and len(out) == count): return {"lines": "[]"}
    return {"lines": json.dumps([re.sub(r"^(\d+\.\s*)?\[[^\]]{1,20}\]\s*", "", str(t).strip()) for t in out], ensure_ascii=False)}  # model echoes "3. [S01]"


def brief_node(args):
    """MC-W3: the model's brief JSON -> goal, one hint per agenda topic, at most 2 open items and 2 watch-outs."""
    return {"brief": json.dumps(clean_brief(parse_json(args.get("raw")), int(args.get("topics") or 0)), ensure_ascii=False)}


def draft_node(args):
    """MC-W4: the rewritten draft without code fences."""
    return {"text": re.sub(r"^```\w*\n?|\n?```$", "", str(args.get("raw") or "").strip()).strip()}


# --- Ask Library (and Prep Brief's search)

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def when_of(mid):
    """ "9 Dec, 09:08" from a meeting id like 20261209-090856."""
    m = re.match(r"(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)", str(mid or ""))
    return f"{int(m[3])} {MONTHS[int(m[2]) - 1]}, {m[4]}:{m[5]}" if m and 1 <= int(m[2]) <= 12 else ""


def source_of(name):
    """Library document name -> (source id, kind, title): "m-<id>__<title>.md" is a meeting, "d-<id>__<file>.md" a prep doc."""
    sid, _, title = re.sub(r"\.md$", "", str(name or "")).partition("__")
    return sid, "meeting" if sid.startswith("m-") else "doc", title or sid


def terms(q):
    """Latin words and Chinese bigrams: which meeting line best matches the question."""
    han = re.findall(r"[一-鿿]+", q)
    return {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", q)} | {h[i:i + 2] for h in han for i in range(len(h) - 1)}


def search_query(args):
    """The question and its translation in one query: meetings mix Chinese and English, so searching both finds far more."""
    return {"query": "\n".join(x for x in (str(args.get("question") or "").strip(), str(args.get("translation") or "").strip()) if x)}


def number_sources(args):
    """Search hits -> numbered notes for the answer, and the sources the app shows; a meeting hit points at its best-matching line."""
    words = terms(f"{args.get('question') or ''} {args.get('translation') or ''}")
    notes, hits = [], []
    for p in args.get("passages") or []:
        if not isinstance(p, dict): continue
        sid, kind, title = source_of(p.get("document_name"))
        text = str(p.get("content") or "").strip()
        if not text: continue
        t = None
        if kind == "meeting":
            best = -1
            for line in text.split("\n"):
                m = re.match(r"\[.*? (\d+):(\d\d)\]", line)
                score = sum(w in line.lower() for w in words)
                if m and score > best: best, t = score, int(m[1]) * 60 + int(m[2])
            when, named = when_of(sid[2:]), not title.startswith("Meeting ")  # auto titles read badly: name it by its date
            label = f'Meeting "{title}" ({when})' if named and when else f'"{title}"' if named else f"Meeting on {when or title}"
        else:
            label = f'Doc "{title}"'
        hits.append({"source": sid, "kind": kind, "title": title, "t": t, "text": text})
        notes.append(f"[{len(hits)}] {label}:\n{text}")
    return {"notes": "\n\n".join(notes) or "none", "sources": json.dumps(hits, ensure_ascii=False)}


def pack_answer(args):
    """The answer and its numbered sources as one JSON reply for the app."""
    return {"result": json.dumps({"answer": str(args.get("raw") or "").strip(), "sources": json.loads(args.get("sources") or "[]")},
                                 ensure_ascii=False)}


if __name__ == "__main__":
    n = json.loads(notes_node({"title": "Meeting 1/1", "raw": 'Sure:\n```json\n{"name": "Budget review", "gist": "g", "summary": ["a", ""],'
                                  ' "decisions": [{"text": "go", "t": "1:05"}], "actions": [{"text": "send deck", "t": "2:00"}, {"text": ""}]}\n```'})["notes"])
    assert n["name"] == "Budget review" and n["title"] == "Meeting 1/1" and n["summary"] == ["a"]
    assert n["decisions"] == [{"text": "go", "t": 65}] and len(n["actions"]) == 1 and n["actions"][0]["id"] == "a1"
    try: notes_node({"raw": "no json here"}); raise AssertionError
    except ValueError: pass
    assert json.loads(tidy_node({"raw": '["1. [S01] Hello.", "OK."]', "count": 2})["lines"]) == ["Hello.", "OK."]
    assert tidy_node({"raw": '["only one"]', "count": 2})["lines"] == "[]"
    b = json.loads(brief_node({"raw": '{"goal": "win", "topics": ["x"], "open": ["1", "2", "3"]}', "topics": 2})["brief"])
    assert b == {"goal": "win", "topics": ["x", ""], "open": ["1", "2"], "watch": []}
    assert draft_node({"raw": "```text\nHi all\n```"})["text"] == "Hi all"
    assert when_of("20261209-090856") == "9 Dec, 09:08" and when_of("seed-x") == ""
    assert search_query({"question": "pricing?", "translation": "价格？"})["query"] == "pricing?\n价格？"
    r = number_sources({"question": "when is the flight", "translation": "", "passages": [
        {"document_name": "m-20261209-090856__Meeting 9/12/2026.md", "content": "[Ray 0:05] hello\n[S02 1:10] the flight is at 9 am"},
        {"document_name": "d-ab12__specs.pdf.md", "content": "On-prem is supported."}, {"document_name": "x", "content": ""}]})
    src = json.loads(r["sources"])
    assert [s["kind"] for s in src] == ["meeting", "doc"] and src[0]["t"] == 70 and src[0]["source"] == "m-20261209-090856"
    assert r["notes"].startswith("[1] Meeting on 9 Dec, 09:08:") and '[2] Doc "specs.pdf"' in r["notes"]
    assert number_sources({"passages": []}) == {"notes": "none", "sources": "[]"}
    assert json.loads(pack_answer({"raw": " Yes [1] ", "sources": r["sources"]})["result"])["answer"] == "Yes [1]"
    print("rules selftest ok")
