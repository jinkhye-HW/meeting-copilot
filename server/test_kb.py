"""Self-check for the knowledge features against the running server (127.0.0.1:8620).
Run: .venv/bin/python test_kb.py   (uploads sample/prep-notes-SAMPLE.md, asks questions, tries the live copilot cards)"""
import asyncio, atexit, json, os, time

import requests

import app  # the live-card test below runs the server's own code

H = {"x-token": os.environ.get("APP_TOKEN") or app.TOKEN}
S = "http://127.0.0.1:8620"

# 1. upload a prep doc and wait for it to be indexed
with open(os.path.join(os.path.dirname(__file__), "sample", "prep-notes-SAMPLE.md"), "rb") as f:
    doc = requests.post(f"{S}/docs", headers=H, files={"file": ("prep-notes-SAMPLE.md", f)}).json()
for _ in range(90):  # RAGFlow chunks and embeds in the background
    st = {d["id"]: d["status"] for d in requests.get(f"{S}/docs", headers=H).json()}
    if st.get(doc["id"]) == "ready": break
    assert not str(st.get(doc["id"])).startswith("error"), st
    time.sleep(2)
assert st.get(doc["id"]) == "ready", st
print("doc indexed", doc["id"])
atexit.register(requests.delete, f"{S}/docs/{doc['id']}", headers=H)  # remove the sample doc even when an assert fails

# 2. chat over docs + meetings
for q, want in [("Can the solution be deployed on-prem?", "doc"), ("哪个会议提到明天早上九点的飞机？", "meeting")]:
    r = requests.post(f"{S}/ask", headers=H, json={"q": q}).json()
    print(f"\nQ: {q}\nA: {r['answer']}\n   top source: {r['sources'][0]['kind']} · {r['sources'][0]['title']} @ {r['sources'][0]['t']}")
    assert r["sources"][0]["kind"] == want, r["sources"][0]

# 3. copilot cards: feed a conversation, see which card (if any) comes back
got = []
class FakeWS:
    async def send_text(self, m): got.append(json.loads(m))

def card(lines, minutes=2):
    """lines: [(mic|call, text)] spread over `minutes`; returns the card kind shown after the last line, or None."""
    got.clear(); talk = app.new_talk(); talk["t0"] = time.time() - minutes * 60
    for i, (who, text) in enumerate(lines): talk["lines"][(who, i)] = (minutes * 60 * i / len(lines), who, text)
    asyncio.run(app.Translator(FakeWS(), "en", talk, "call").copilot())
    c = got[0]["data"] if got else None
    print(f"\n{lines[-1][1]!r} -> {c and c['kind']}: {c and c['a']}")
    return c and c["kind"]

hello = [("mic", "大家好，今天主要聊一下你们的文档审核项目。"), ("call", "好的，欢迎欢迎。")]
assert card(hello + [("call", "你们的方案可以本地部署吗？数据会不会出境？")]) == "answer"
assert card(hello + [("call", "我们比较担心客户数据会被传到国外的服务器。")]) == "answer"  # a concern, no question word
assert card(hello + [("mic", "我们的PoC两周就能做完。")]) == "heads-up"  # notes say 4 weeks
assert card(hello + [("call", "部署方案我们清楚了，挺好的。"), ("mic", "那今天就先到这里吧，谢谢大家。")], 25) in ("missing", "ask")  # goals never came up
for chat in ("好的，我们先休息五分钟。", "可可以吗，强哥？", "你明天能不能先飞过去跟刘毅见一面？"):  # small talk / colleague instructions
    assert card(hello + [("mic", chat)]) is None, chat

print("\nOK")
