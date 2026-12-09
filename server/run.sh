#!/bin/sh
# start/restart the backend on 127.0.0.1:8620
cd "$(dirname "$0")"
[ -f server.pid ] && kill "$(cat server.pid)" 2>/dev/null; sleep 1
nohup .venv/bin/uvicorn app:app --host 127.0.0.1 --port 8620 > server.log 2>&1 &
echo $! > server.pid
