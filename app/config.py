import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")

VIDEO_W, VIDEO_H, FPS = 1080, 1920, 30
