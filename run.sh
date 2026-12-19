#!/usr/bin/env bash
# Jalankan Video Remix Studio (Mac / Linux)
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
echo "Buka http://localhost:8000 di browser"
uvicorn app.main:app --host 127.0.0.1 --port 8000
