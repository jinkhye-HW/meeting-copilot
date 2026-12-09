# Meeting Copilot

A Windows app that sits on top of any meeting (Teams, WeLink, Zoom, or a meeting room).

**During the meeting**
- A subtitle bar at the bottom of the screen, hidden from screen share.
- Live captions of everyone talking, with Chinese â‡„ English translation.
- *(next)* Your backup when you blank out: when someone asks a question, a short suggested answer from your prep docs and past meetings.

**After the meeting**
- The recording is split into separate speakers, even when many people share one "Meeting Room" login. Name a speaker once and it applies to every line.
- Click any line to hear that moment.
- *(next)* Summary, decisions, promises (who, what, by when, linked to the quote), and a draft follow-up email. Never sent automatically.

**Across all meetings** *(next)*
- Prep docs and meetings go into one library. Ask "which meeting was it where someone said X?" and get the meeting and the moment.

## How it fits together

```
Windows app (thin)  â”€â”€SSH tunnelâ”€â”€â–º  server/ (FastAPI on the Linux server, 127.0.0.1:8620)
  overlay: mic + call audio            /live     â†’ MOSS live (captions) + DeepSeek Flash (translation)
  library: transcripts, speakers       /diarize  â†’ MOSS transcribe-diarize-pro (who said what)
                                       (next) Studio workflow (notes), RAGFlow + bge-m3 (library), DeepSeek (answers)
```

All API keys stay on the server. The app only holds a shared `APP_TOKEN`.

## Run

**Server** (`/opt/meeting-copilot` on ecs-jinkhye)
```sh
python3 -m venv .venv && .venv/bin/pip install fastapi uvicorn websockets requests python-multipart
# .env: MOSS_API_KEY, MODELARTS_BASE_URL, MODELARTS_API_KEY, APP_TOKEN
./run.sh                                  # starts uvicorn on 127.0.0.1:8620
.venv/bin/python test_live.py <audio> 30  # self-check: streams a file, expects captions + translations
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
- If you use speakers instead of headphones, your mic also hears the call, so "them" can show up twice.
- Audio is processed by MOSS's cloud in China.

