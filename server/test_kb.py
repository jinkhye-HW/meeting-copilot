"""Self-check for the knowledge features against the running server (127.0.0.1:8620).
Run: .venv/bin/python test_kb.py   (uploads sample/prep-notes-SAMPLE.md, asks questions, tries a live suggestion)"""
import asyncio, json, os, time

import requests

import app  # loads the same index files the server uses

H = {"x-token": os.environ.get("APP_TOKEN") or app.TOKEN}
S = "http://127.0.0.1:8620"

# 1. upload a prep doc and wait for it to be indexed
with open(os.path.join(os.path.dirname(__file__), "sample", "prep-notes-SAMPLE.md"), "rb") as f:
    doc = requests.post(f"{S}/docs", headers=H, files={"file": ("prep-notes-SAMPLE.md", f)}).json()
for _ in range(60):
    st = {d["id"]: d["status"] for d in requests.get(f"{S}/docs", headers=H).json()}
    if st.get(doc["id"]) == "ready": break
    assert not str(st.get(doc["id"])).startswith("error"), st
    time.sleep(1)
assert st.get(doc["id"]) == "ready", st
print("doc indexed", doc["id"])

# 2. chat over docs + meetings
for q, want in [("Can the solution be deployed on-prem?", "doc"), ("哪个会议提到明天早上九点的飞机？", "meeting")]:
    r = requests.post(f"{S}/ask", headers=H, json={"q": q}).json()
    print(f"\nQ: {q}\nA: {r['answer']}\n   top source: {r['sources'][0]['kind']} · {r['sources'][0]['title']} @ {r['sources'][0]['t']}")
    assert r["sources"][0]["kind"] == want, r["sources"][0]

# 3. live suggestion: a customer question during the meeting
got = []
class FakeWS:
    async def send_text(self, m): got.append(json.loads(m))
app.kb.load()
asyncio.run(app.Translator(FakeWS(), "en").suggest("你们的方案可以本地部署吗？数据会不会出境？"))
print("\nsuggestion:", got)
assert got and got[0]["action"] == "suggestion" and got[0]["data"]["a"], "no suggestion for an answerable question"
got.clear()
for chat in ("好的，我们先休息五分钟。", "可可以吗，强哥？", "你明天能不能先飞过去跟刘毅见一面？"):  # small talk / colleague instructions
    asyncio.run(app.Translator(FakeWS(), "en").suggest(chat))
    assert not got, f"suggested on {chat!r}: {got}"

requests.delete(f"{S}/docs/{doc['id']}", headers=H)
print("\nOK")
