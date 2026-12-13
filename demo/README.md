# Demo video kit

Everything that makes `out/meeting-copilot-demo-v2.mp4` (v1: `meeting-copilot-demo.mp4`, subtitles timed by length), the Chinese demo video for the competition (about 4 min, 1920x1080).
The meeting is synthetic: scripted lines, edge-tts voices, Pexels stock clips for the faces. No real people were recorded.

## What is in here

| File | What it does |
|---|---|
| `script.py` | The people and every line of the three meetings (two earlier ones for the history, plus the live call). Card triggers are written into the live call on purpose. |
| `make_audio.py` | Turns the script into meeting audio with room sound (runs on the server: needs the venv's edge-tts) -> `out/<meeting>.wav` + `.json` timeline |
| `build_docs.py` | The 5 knowledge-base documents (solution .docx, commercial guidelines .pdf, PoC plan .pptx, customer profile .md, reference case .md) -> `docs/` |
| `check_live.py` | Dry run without recording: streams `out/live.wav` into the server's live endpoint and prints the captions, cards and agenda ticks |
| `stage.html` + `stock/` | The fake video call: 6 tiles playing the stock clips, the speaker lit by the timeline in `out/live.js` |
| `record.py` | Records the screen on a Windows PC (see below) |
| `narration.py` | The Chinese voice-over, one line per scene |
| `edit.py` | Cuts the recordings, adds voice-over, subtitles and the meeting's own audio -> `out/meeting-copilot-demo.mp4` |
| `out/` | The recordings used for the current video: `live.mp4` (take 5), `app.mp4`, `studio.mp4`, their `.json` scene times, `live-cuts.json`, `vo/`, and the final video |

## Rebuild the video from the recordings in `out/`

On a Windows PC with Python 3.12, `pip install playwright imageio-ffmpeg numpy` and ssh access to ecs-jinkhye:

    python edit.py          # about 3 min; add --vo to make the voice-over again after changing narration.py

To change which part of the meeting is shown, edit `out/live-cuts.json`. Each scene is `[start, end, when the narrator starts]`
in seconds of `out/live.mp4`, and `offset` is the gap between the video and `out/live.wav` (5.5 s for take 5).
The short zooms are `ZOOM` in `edit.py`: scene time, centre and zoom.

## Record again

Needs the Meeting Copilot app (`../app`) set up on the PC, with its server on ecs-jinkhye reachable.

1. Set the display to **1920 x 1080**. The video is 16:9, and `record.py` refuses to record otherwise. Turn on Do Not Disturb.
2. `python record.py preview`: puts the call on screen exactly as it will be recorded and saves `out/preview.png`, recording nothing. Look at it first.
3. `python record.py live`: the call, about 4 min, hands off. The app listens to `out/live.wav` as its microphone and saves the meeting when the call ends.
   Cards and agenda ticks come from the live model, so every take differs. Check the take, then set `out/live-cuts.json` to where the cards actually show.
4. `python record.py tour`: the app itself (knowledge base, brief, transcript, naming two speakers, notes, email rewritten in English, Ask with a citation).
   Set `MEETING` in `record.py` to the meeting id from step 3. The tour resets that meeting first: the two far-mic speakers are unnamed again and the notes are back in Chinese.
   `python record.py tour-preview` saves one screenshot per scene instead.
5. `ssh -N -L 18088:127.0.0.1:80 ecs-jinkhye`, then `python record.py studio` for the AgentStudio scene.
6. `python edit.py`

Each take adds a meeting to the app. Delete the ones you don't use, in the app or with `DELETE /meetings/<id>`.

## Making the meeting itself again

On ecs-jinkhye, in `/opt/meeting-copilot/demo`: `../.venv/bin/python make_audio.py out` makes `out/live.wav` + `out/live.json`.
For the video's soundtrack, also make the same meeting without room hiss: `CLEAN=1 ../.venv/bin/python make_audio.py out-clean`, then copy `out-clean/live.wav` to `out/live-clean.wav`. The timing is identical; the app records the noisy one, the video plays the clean one.
Copy them to the PC's `demo/out/`, and write `out/live.js` as `const TL = ` followed by the JSON. `stage.html` reads it.
