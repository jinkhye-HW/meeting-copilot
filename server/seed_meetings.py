"""Add already-diarized MOSS outputs to the knowledge index (e.g. meetings recorded before the app existed).
Run: .venv/bin/python seed_meetings.py <diarized.json> <title> [...]   then ./run.sh so the server reloads the index."""
import json, pathlib, sys

import kb

args = sys.argv[1:]
for path, title in zip(args[::2], args[1::2]):
    d = json.loads(pathlib.Path(path).read_text())
    mid = "seed-" + pathlib.Path(path).stem
    kb.put({"id": f"m-{mid}", "kind": "meeting", "meeting": mid, "title": title, "names": {}}, kb.chunk_meeting(d["segments"]))
    print("indexed", mid, title)
