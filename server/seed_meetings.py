"""Add already-diarized MOSS outputs to the library (e.g. meetings recorded before the app existed).
Run: .venv/bin/python seed_meetings.py <diarized.json> <title> [...]   (RAGFlow indexes them in the background)"""
import json, pathlib, shutil, sys

import app

args = sys.argv[1:]
for path, title in zip(args[::2], args[1::2]):
    mid = "seed-" + pathlib.Path(path).stem
    (app.DATA / mid).mkdir(exist_ok=True); shutil.copy(path, app.DATA / mid / "diarized.json")  # so renames can re-index it
    app.index_meeting(mid, json.loads(pathlib.Path(path).read_text())["segments"], title, {})
    print("indexed", mid, title)
