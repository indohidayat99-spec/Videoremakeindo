@echo off
REM Jalankan Video Remix Studio (Windows)
cd /d %~dp0
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
if not exist .env copy .env.example .env
echo Buka http://localhost:8000 di browser
uvicorn app.main:app --host 127.0.0.1 --port 8000
