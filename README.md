# Meeting Copilot

A Windows app that sits on top of any meeting (Teams, WeLink, Zoom, or a meeting room).

The app opens to a main window: **Start live captions**, **Ask**, **Meetings**, **Knowledge**, **Settings**.

**Before the meeting**
- Drop prep material (PDF, Word, PowerPoint, text) into Knowledge.

**During the meeting**
- One caption line at the bottom of the screen, hidden from screen share. Clicks pass through it.
- Shows only your language: Chinese speech appears in English for an English reader (and the other way), streaming as people talk.
- An assistant beside you: after every line it rereads the conversation and your prep docs, and may show one card - Suggested answer (a fact they asked about), Heads-up (something said contradicts your notes), Not covered yet (a goal from your notes that hasn't come up), You could ask (a question to move things on). Quiet by default, coaching cards at most every 45 s, hidden from screen share.

**After the meeting**
- The recording is split into separate speakers, even when many people share one "Meeting Room" login. Name a speaker once and it applies to every line.
- Click any line to hear that moment.
- The meeting is added to the library automatically.
- *(next)* Summary, decisions, promises (who, what, by when, linked to the quote), and a draft follow-up email. Never sent automatically.

**Across all meetings**
- Ask: chat over all meetings and prep docs ("which meeting mentioned the 9 am flight?"). Answers cite the meeting and the moment; click to play it.

## Competition materials
- `slides/index.html` - the deck (open in a browser; arrow keys to move)
- Demo video (Chinese, ~4 min): [release v1.0](https://github.com/jinkhye-HW/meeting-copilot/releases/tag/v1.0); rebuilt by `demo/` - see `demo/README.md`. Meeting audio is synthetic, people are stock footage, the customer is fictional.

## How it fits together

```
Windows app (thin)  --SSH tunnel-->  server/ (FastAPI on the Linux server, 127.0.0.1:8620)
  caption pill: mic + call audio       /live     -> MOSS live (captions) + DeepSeek Flash (streaming translation)
  main window: ask, meetings,          /diarize  -> MOSS transcribe-diarize-pro (who said what), then into the library
  knowledge, settings                  /docs     -> text out of the file, then into the library (library.py)
                                       live      -> copilot cards: whole conversation + all prep docs -> DeepSeek -> one card or NONE
                                       /ask, notes, tidy, brief, rewrite -> openJiuwen AgentStudio, team space "Meeting Copilot"

AgentStudio space "Meeting Copilot" (built by studio_setup.py; LLM nodes write, Code nodes run rules.py)
  knowledge base  Meeting Copilot Library = RAGFlow dataset (chunking + bge-m3): one doc per meeting / prep doc
  Ask Library     Translate the Question -> Combine Search Query -> Search Meetings and Docs -> Number the Sources
                  -> Answer with Citations -> Pack the Answer
  Prep Brief      Combine Search Query -> Search Meetings and Docs -> Number the Sources -> Write Prep Brief -> Fit Brief to Agenda
  Meeting Notes, Transcript Tidy, Rewrite Draft    LLM -> Code check
  agent           Meeting Copilot: the knowledge base + Meeting Notes, Prep Brief, Rewrite Draft
```
Live paths (captions, translation, copilot cards) call DeepSeek directly: they need sub-second to ~2 s answers.
Ask answers arrive in one piece (~3-5 s): Studio buffers the LLM output.

All API keys stay on the server. The app only holds a shared `APP_TOKEN`.

## Run

**Server** (`/opt/meeting-copilot` on ecs-jinkhye)
```sh
python3 -m venv .venv && .venv/bin/pip install fastapi uvicorn websockets requests python-multipart numpy pypdf python-docx python-pptx
# .env: MOSS_API_KEY, MODELARTS_BASE_URL, MODELARTS_API_KEY, APP_TOKEN, RAGFLOW_URL, RAGFLOW_API_KEY
/root/openjiuwen/usecase/competition/.venv/bin/python studio_setup.py   # AgentStudio space + workflows + agent -> data/studio.json (rerun after editing a prompt or rules.py)
./run.sh                                  # starts uvicorn on 127.0.0.1:8620
python3 rules.py                          # self-check of the Code-node rules
.venv/bin/python test_live.py <audio> 30  # self-check: streams a file, expects captions + streamed translations
.venv/bin/python test_kb.py               # self-check: doc upload, Ask (doc + meeting), live suggestion on/off
.venv/bin/python seed_meetings.py <diarized.json> <title>   # add an older MOSS transcript to the library
```

**Windows app**
```powershell
cd app; npm install
# app\.env: SERVER_URL=http://127.0.0.1:8620, APP_TOKEN=<same as server>, SSH_HOST=ecs-jinkhye (app opens the tunnel)
npm start
```

Hotkeys: `Ctrl+Shift+R` start/stop, `Ctrl+Shift+H` hide/show (or the tray icon). Drag the caption pill to move it; text size and opacity are in its ⋯ menu.
Meetings are saved in `%APPDATA%\meeting-copilot\meetings\<date-time>\`.

## Known limits
- MOSS live has no "who said what"; that comes from the diarize pass after the meeting.
- MOSS live is free until 14 Dec 2026, then about 300 credits per hour. Diarize is 24 credits per hour.
- Diarize takes files up to 60 minutes; longer meetings need splitting (not done yet).
- If you use speakers instead of headphones, your mic also hears the call, so lines can show up twice.
- Audio is processed by MOSS's cloud in China.
