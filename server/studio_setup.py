"""Builds Meeting Copilot's AI steps in openJiuwen AgentStudio, in its own team space "Meeting Copilot":
  Ask Library   Meeting Notes   Transcript Tidy   Prep Brief   Rewrite Draft
LLM nodes write, Code nodes (rules.py) decide shape and limits; Ask Library and Prep Brief search the knowledge base
"Meeting Copilot Library" (a RAGFlow dataset; library.py fills it). Plus the agent "Meeting Copilot" with that knowledge
base and the workflows. Idempotent: rerun after changing a prompt or rules.py. Writes data/studio.json, which app.py reads.

Run on ecs-jinkhye:  /root/openjiuwen/usecase/competition/.venv/bin/python studio_setup.py [--check-code]
Uses the competition helpers (usecase/competition/common/wf.py: node builders, upsert/publish, the ModelArts model)."""
import json
import os
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, "/root/openjiuwen/usecase/competition/common")
import env  # noqa: E402
import requests  # noqa: E402
import wf  # noqa: E402
from wf import bf, code, edges, end, field, layout, llm  # noqa: E402

SPACE = "Meeting Copilot"
RULES = HERE / "rules.py"


LIBRARY = "Meeting Copilot Library"  # RAGFlow dataset + Studio knowledge base: meetings and prep docs (library.py fills it)
KB = {}  # {"id": Studio knowledge-base id}, set in main() before the workflows that search it are built


def ref(node, var, name=None):
    return field(name or var, ref=(node, var))


def rule(nid, name, inputs, outs, entry):
    """Code node running rules.<entry>."""
    return code(nid, name, inputs, [field(o) for o in outs], wf.code_source(RULES, entry=entry))


def linear(nodes):
    ids = [n["id"] for n in nodes]
    return nodes, edges(list(zip(ids, ids[1:]))), layout([[i] for i in ids])


def chain(tpl, inputs, write, check, system, template, entry, code_inputs, out, max_tokens):
    """Start(inputs) -> LLM node named `write` -> Code node named `check` (runs rules.<entry>) -> End(out)."""
    return linear([wf.start(tpl, inputs),
                   llm("node_llm", write, [ref("node_start", n) for n, _, _ in inputs], system, template, max_tokens=max_tokens),
                   rule("node_rules", check, [ref("node_llm", "output", "raw")] + [ref("node_start", n) for n in code_inputs], [out], entry),
                   end([ref("node_rules", out)], "{{" + out + "}}")])


def search(question, translation):
    """Combine Search Query -> Search Meetings and Docs -> Number the Sources (outputs notes, sources)."""
    hits = field("passages", "array", ref=("node_kb", "output_list"), schema=wf.obj_schema(wf.KB_COLS))
    return [rule("node_query", "Combine Search Query", [question, translation], ["query"], "search_query"),
            wf.kb("node_kb", "Search Meetings and Docs", [(KB["id"], LIBRARY, "Meeting transcripts, meeting notes and prep docs")],
                  ref("node_query", "query"), top_k=8, threshold=0.2),
            rule("node_sources", "Number the Sources", [question, translation, hits], ["notes", "sources"], "number_sources")]


def ask(tpl):
    return linear([wf.start(tpl, [S("question", "The user's question"), S("history", "Earlier turns of this chat, or none")]),
                   llm("node_translate", "Translate the Question", [ref("node_start", "question")], TRANSLATE_SYS, "{{question}}", max_tokens=150),
                   *search(ref("node_start", "question"), ref("node_translate", "output", "translation")),
                   llm("node_answer", "Answer with Citations", [ref("node_start", "question"), ref("node_start", "history"),
                                                                 ref("node_sources", "notes")], ASK_SYS,
                       "Earlier in this chat:\n{{history}}\n\nQuestion: {{question}}\n\nNotes:\n{{notes}}", max_tokens=700),
                   rule("node_pack", "Pack the Answer", [ref("node_answer", "output", "raw"), ref("node_sources", "sources")], ["result"], "pack_answer"),
                   end([ref("node_pack", "result")], "{{result}}")])


def brief(tpl):
    return linear([wf.start(tpl, [S("title", "Meeting title"), S("agenda", "Numbered agenda"), S("topics", "How many agenda topics"),
                                  S("actions", "Open action items")]),
                   *search(ref("node_start", "title", "question"), ref("node_start", "agenda", "translation")),
                   llm("node_llm", "Write Prep Brief", [ref("node_start", "title"), ref("node_start", "agenda"), ref("node_start", "actions"),
                                                        ref("node_sources", "notes")], BRIEF_SYS,
                       "Meeting: {{title}}\nAgenda:\n{{agenda}}\n\nOpen action items:\n{{actions}}\n\nNotes:\n{{notes}}", max_tokens=500),
                   rule("node_rules", "Fit Brief to Agenda", [ref("node_llm", "output", "raw"), ref("node_start", "topics")], ["brief"], "brief_node"),
                   end([ref("node_rules", "brief")], "{{brief}}")])


S = lambda n, d: (n, "string", d)

NOTES_SYS = """You write notes from a meeting transcript. Lines start with [m:ss speaker]; speaker ? = not named. Name a person only if
the transcript or speaker label gives the name; otherwise describe them without a label (e.g. "the team agreed", "one attendee
will") and leave owner empty. Use they/them, never guess he/she. Write every field in the language the user names (Language: ...),
even when the meeting was held in another language; keep names, products and terms like RMiT or PoC as they are. Reply with one
JSON object only:
{"name": "a short name for the meeting, 3 to 6 words, e.g. Liu Yi return trip",
 "gist": "the meeting at a glance: one or two short sentences, at most 30 words, what it was about and where it landed",
 "summary": [up to 3 short strings: what the meeting was about and where it landed],
 "decisions": [{"text": "a decision that was actually agreed", "t": "m:ss where it was said"}],
 "actions": [{"text": "a task or promise someone took on, starting with a verb", "owner": "name or empty", "due": "deadline as said, e.g. Friday or 15 Dec, or empty", "t": "m:ss"}],
 "minutes": "the minutes as a ready-to-send plain-text email to the attendees: a one-line greeting, then Summary, Decisions and Action items as short - bullets (an action item reads owner - task - due, leaving out an unknown owner or due date entirely), then a one-line sign-off. No subject line."}
Only what was really said: no invented decisions, owners or dates. Empty lists are fine."""

TIDY_SYS = """You tidy a speech transcript for reading. For each numbered line: remove filler words (um, uh, 呃, 啊, filler 那个/就是),
stutters and repeated words, and fix punctuation. Keep the language, meaning and tone; never translate, summarise, merge or add
content. Reply with only a JSON array of strings, one per line, in order, exactly as many as the user says."""

BRIEF_SYS = """Write a prep brief the user takes in at a single glance right before a meeting. Use only the notes and open action
items given. Reply with one JSON object only:
{"goal": "what this meeting must achieve, at most 15 words",
 "topics": [one hint per agenda topic, same order: the single most useful fact or line to say, at most 12 words, or "" if the notes have nothing],
 "open": [at most 2 open action items that matter for this meeting, at most 12 words each, owner and due date if known],
 "watch": [at most 2 numbers, dates or promises to get right, at most 12 words each]}
Never write speaker codes like S01; use they/them. Write in the language of the agenda."""

DRAFT_SYS = """You edit a draft exactly as the user instructs. Change only what the instruction asks for and keep everything else
word for word, including layout and bullets. Do not reply to the user or explain: output only the full new draft."""

TRANSLATE_SYS = """Translate the user's question: if it is Chinese, into English; otherwise into Simplified Chinese, the way people
would say it in a meeting. Output only the translation."""

ASK_SYS = """You answer questions about the user's own meetings and prep documents, using only the numbered notes. Write the whole
answer in the language of the Question line (a Chinese question gets a Chinese answer), even when the notes are in English. The reader must get it at a glance:
- First line: the direct answer in one short sentence, key fact in **bold**.
- Then, only if it adds something, up to 4 bullets ("- "), one per meeting or doc, each starting with its name in **bold** exactly as
  the note labels it (e.g. **9 Dec, 09:08**), then a few words.
- Under 70 words. No headings, tables or closing summary.
- Meeting lines start with [speaker time]. Say a speaker's name only if it is a real name (e.g. Ray); for codes like S01 say
  "someone" or leave the speaker out. Never write the [S01 0:11] codes, and use they/them, never he/she.
- Cite the note like [1] at the end of each sentence or bullet that uses it.
If the notes are "none" or don't contain the answer, say so in one sentence."""

WORKFLOWS = {  # key (used by app.py) -> (name, code, description, build)
    "ask": ("Ask Library", "ask_library", "Answers a question from past meetings and prep docs, with numbered citations",
            lambda t: ask(t)),
    "notes": ("Meeting Notes", "meeting_notes", "Turns a transcript into a gist, summary, decisions, action items and a minutes email",
              lambda t: chain(t, [S("title", "Meeting title"), S("language", "English or Simplified Chinese"),
                                  S("transcript", "Lines like [m:ss speaker] text")], "Write Meeting Notes", "Check Notes Format",
                              NOTES_SYS, "Language: {{language}}\nMeeting: {{title}}\n\n{{transcript}}", "notes_node", ["title"], "notes", 3000)),
    "tidy": ("Transcript Tidy", "transcript_tidy", "Removes fillers and stutters from transcript lines, one line in, one line out",
             lambda t: chain(t, [S("count", "How many lines"), S("terms", "Names and terms to spell exactly, comma-separated, or empty"),
                                 S("lines", "Numbered lines like 1. [S01] text")], "Tidy Transcript Lines", "Check Line Count", TIDY_SYS,
                             "Lines: {{count}}\nSpell these names and terms exactly like this when a line means them: {{terms}}\n\n{{lines}}",
                             "tidy_node", ["count"], "lines", 8000)),
    "brief": ("Prep Brief", "prep_brief", "Writes a one-glance brief for the next meeting from its agenda, past notes and open actions",
              lambda t: brief(t)),
    "draft": ("Rewrite Draft", "rewrite_draft", "Applies one instruction to a draft, such as the minutes email",
              lambda t: chain(t, [S("instruction", "What to change"), S("text", "The draft")], "Apply the Change", "Clean Up Draft",
                              DRAFT_SYS, "Instruction: {{instruction}}\n\nDraft:\n{{text}}", "draft_node", [], "text", 6000)),
}

AGENT_SYS = """You are Meeting Copilot's assistant. Answer questions about past meetings and prep docs from the knowledge base,
naming the meeting or doc you used. Use Meeting Notes to write notes from a transcript the user pastes, Prep Brief for a prep brief,
Rewrite Draft to change a draft as asked. Never send anything yourself: drafts are for the user to send."""


def space():
    """Id of the team space SPACE; created on first run."""
    ws = bf.call("POST", "agent-manager/workspace/init")["workspaceList"]
    found = next((w["id"] for w in ws if w.get("name") == SPACE and w.get("type") == "TEAM"), None)
    return found or bf.call("POST", "agent-manager/workspace", body={"name": SPACE, "description": "Meeting Copilot: notes, tidy, brief, rewrite"})["id"]


def library(ws):
    """RAGFlow dataset LIBRARY linked into the space as a Studio knowledge base, through the space's own RAGFlow connection.
    Returns (dataset id, knowledge-base id)."""
    e = env.load()
    v2, q = f"{bf.MANAGER}/v2/{bf.PROJECT}/agent-manager", {"workspace_id": ws}
    conns = requests.get(f"{v2}/third-party/knowledge-bases/connections", params={**q, "offset": 0, "limit": 50}, headers=wf.H, timeout=60).json()["items"]
    cid = next((c["id"] for c in conns if c["connector_id"] == "Ragflow"), None)
    conn = {"name": "RAGFlow", "description": "Meeting Copilot library", "connector_id": "Ragflow",
            "params": [{"code": "endpoint", "value": "http://172.18.0.1:9380"}, {"code": "APIKey", "value": e["RAGFLOW_API_KEY"]},
                       {"code": "knowledge_base_detail_url", "value": "http://localhost:8380/dataset/files/{{id}}"}]}
    if not cid:
        r = requests.post(f"{v2}/third-party/knowledge-bases/connections", params=q, headers=wf.H, timeout=60, json=conn)
        if r.status_code >= 300: raise RuntimeError(f"RAGFlow connection: {r.status_code} {r.text[:500]}")
        cid = next(c["id"] for c in requests.get(f"{v2}/third-party/knowledge-bases/connections", params={**q, "offset": 0, "limit": 50},
                                                 headers=wf.H, timeout=60).json()["items"] if c["connector_id"] == "Ragflow")
    # Studio bug: in a new team space, creating the connection writes the runtime's copy as the built-in "OpenJiuwen" one, so
    # searches fail with "model_config with model_service_id is required". Saving it once more writes it correctly.
    r = requests.put(f"{v2}/third-party/knowledge-bases/connections/{cid}", params=q, headers=wf.H, timeout=60, json=conn)
    if r.status_code >= 300: raise RuntimeError(f"RAGFlow connection: {r.status_code} {r.text[:500]}")
    rf, rh = e["RAGFLOW_URL"].rstrip("/") + "/api/v1", {"Authorization": f"Bearer {e['RAGFLOW_API_KEY']}"}
    ds = next((d for d in requests.get(f"{rf}/datasets", headers=rh, params={"page_size": 100, "name": LIBRARY}, timeout=60).json()["data"] or []
               if d["name"] == LIBRARY), None)
    if not ds:  # one transcript line per chunk boundary; ~256 tokens keeps a hit close to the moment it points at
        r = requests.post(f"{rf}/datasets", headers=rh, timeout=60, json={"name": LIBRARY, "parse_type": 1, "parser_id": "naive", "embedding_model": wf.RAGFLOW_EMBEDDING,
                                                                       "parser_config": {"chunk_token_num": 256, "delimiter": "\n"}}).json()
        if r.get("code") != 0: raise RuntimeError(f"RAGFlow dataset: {r.get('message')}")
        ds = r["data"]
    kid = wf.kb_id(ds["id"])
    if not kid:
        r = requests.post(f"{v2}/knowledge-bases/external", params=q, headers=wf.H, timeout=60,
                          json={"knowledge_base_connection_id": cid, "knowledge_base_external_ids": [ds["id"]]})
        kid = wf.kb_id(ds["id"])
        if not kid: raise RuntimeError(f"Studio did not add {LIBRARY}: {r.status_code} {r.text[:500]}")
    return ds["id"], kid


def main():
    runpy.run_path(str(RULES), run_name="__main__")  # rules.py self-test: the Code nodes run this same file
    if "--check-code" in sys.argv: return
    os.environ["STUDIO_WORKSPACE"] = ws = space()
    wf.init()
    print(f"space: {SPACE} ({ws})")
    dataset, KB["id"] = library(ws)
    print(f"knowledge base: {LIBRARY} (RAGFlow {dataset}, Studio {KB['id']})")
    out = {"workspace": ws, "library": {"dataset": dataset, "kb": KB["id"]}, "workflows": {}}
    for key, (name, code_name, desc, build) in WORKFLOWS.items():
        wid, vid = wf.upsert_workflow(name, code_name, desc, build)
        out["workflows"][key] = {"id": wid, "version": vid}
        print(f"workflow: {name} ({wid}, {vid})")
    aid = wf.upsert_agent("Meeting Copilot", "Answers from your meetings and prep docs; writes notes, briefs and minutes", AGENT_SYS,
                          "Ask about a past meeting, or paste a transcript or a draft.",
                          ["What did we promise the customer?", "Write notes from this transcript", "Shorten this email"],
                          {w["id"]: w["version"] for k, w in out["workflows"].items() if k in ("notes", "brief", "draft")}, kbs=[KB["id"]])
    out["agent"] = aid
    print(f"agent: Meeting Copilot ({aid})")
    (HERE / "data").mkdir(exist_ok=True)
    (HERE / "data" / "studio.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
