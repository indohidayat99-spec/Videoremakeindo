"""Penyimpanan proyek sederhana berbasis file JSON (data/<id>/project.json)."""
import json
import threading
import time
import uuid
from pathlib import Path

from .config import DATA_DIR

_lock = threading.RLock()


def project_dir(pid: str) -> Path:
    d = DATA_DIR / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def create_project(name: str) -> dict:
    p = {
        "id": new_id(),
        "name": name or "Proyek baru",
        "created": time.time(),
        "reference": None,
        "analysis": None,
        "scripts": [],
        "task": {"state": "idle", "message": "", "error": None},
    }
    save(p)
    return p


def load(pid: str) -> dict:
    with _lock:
        f = DATA_DIR / pid / "project.json"
        if not f.exists():
            raise KeyError(pid)
        return json.loads(f.read_text(encoding="utf-8"))


def save(p: dict) -> None:
    with _lock:
        f = project_dir(p["id"]) / "project.json"
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(f)


def update(pid: str, fn) -> dict:
    """Muat, ubah lewat fn(p), lalu simpan secara atomik."""
    with _lock:
        p = load(pid)
        fn(p)
        save(p)
        return p


def list_projects() -> list[dict]:
    out = []
    for f in DATA_DIR.glob("*/project.json"):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            out.append({"id": p["id"], "name": p["name"], "created": p["created"],
                        "scripts": len(p.get("scripts", []))})
        except Exception:
            continue
    return sorted(out, key=lambda x: -x["created"])


def delete_project(pid: str) -> None:
    import shutil
    with _lock:
        shutil.rmtree(DATA_DIR / pid, ignore_errors=True)
