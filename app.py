import argparse
import asyncio
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import uvicorn
import yt_dlp
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from database import Database
from downloader import DownloadManager, DownloadRequest, get_ffmpeg_path

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

db = Database()
manager = DownloadManager(db)


class ConnectionHub:
    def __init__(self) -> None:
        self.clients: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self.clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self.clients.discard(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self.clients)
        dead: List[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self.clients.discard(ws)


hub = ConnectionHub()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    loop = asyncio.get_running_loop()
    manager.attach_event_loop(loop, hub.broadcast)
    yield


app = FastAPI(title="Social Downloader Studio", lifespan=lifespan)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- Pydantic Models ---
class AnalyzeBody(BaseModel):
    url: str
    cookies_browser: Optional[str] = None


class DownloadBody(BaseModel):
    url: str
    mode: str = "video"
    video_quality: str = "1080"
    video_format: str = "mp4"
    audio_format: str = "mp3"
    audio_quality: str = "320"
    download_dir: Optional[str] = None
    embed_thumbnail: Optional[bool] = None
    embed_metadata: Optional[bool] = None
    sponsorblock: Optional[bool] = None
    download_subtitles: bool = False
    subtitle_langs: str = "tr,en"
    embed_subtitles: bool = False
    clip_start: Optional[str] = None
    clip_end: Optional[str] = None
    cookies_browser: Optional[str] = None
    title_hint: Optional[str] = None
    thumbnail_hint: Optional[str] = None
    uploader_hint: Optional[str] = None
    duration_hint: Optional[int] = None


class BatchDownloadBody(BaseModel):
    items: List[DownloadBody]


class OpenFileBody(BaseModel):
    path: Optional[str] = None
    reveal: bool = True


# --- Routes ---
@app.get("/")
async def serve_index():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="UI dosyası bulunamadı.")
    return FileResponse(str(index_path))


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await hub.connect(ws)
    try:
        await ws.send_json({"type": "init", "data": {"tasks": manager.get_all_tasks()}})
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        await hub.disconnect(ws)
    except Exception:
        await hub.disconnect(ws)


@app.get("/api/status")
async def get_status():
    settings = db.get_settings()
    stats = db.get_stats()
    ffmpeg_path = get_ffmpeg_path()
    return {
        "yt_dlp_version": yt_dlp.version.__version__,
        "ffmpeg_available": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path or "",
        "download_dir": settings["download_dir"],
        "stats": stats,
    }


@app.post("/api/analyze")
async def analyze_url(body: AnalyzeBody):
    url = (body.url or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="Lütfen geçerli bir URL girin.")
    try:
        result = await asyncio.to_thread(manager.analyze_url, url, body.cookies_browser)
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/download")
async def start_download(body: DownloadBody):
    if not body.url.strip():
        raise HTTPException(status_code=400, detail="URL boş olamaz.")
    req = DownloadRequest(**body.model_dump())
    task = manager.enqueue(req)
    return task.to_dict()


@app.post("/api/download/batch")
async def start_batch_download(body: BatchDownloadBody):
    if not body.items:
        raise HTTPException(status_code=400, detail="İndirilecek öğe bulunamadı.")
    tasks = []
    for item in body.items:
        if not item.url.strip():
            continue
        req = DownloadRequest(**item.model_dump())
        tasks.append(manager.enqueue(req).to_dict())
    return {"count": len(tasks), "tasks": tasks}


@app.get("/api/tasks")
async def list_tasks():
    return {"tasks": manager.get_all_tasks()}


@app.post("/api/tasks/{task_id}/cancel")
async def cancel_task(task_id: str):
    ok = manager.cancel_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Görev bulunamadı.")
    return {"ok": True}


@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: str):
    manager.remove_task(task_id)
    return {"ok": True}


@app.post("/api/tasks/clear-finished")
async def clear_finished_tasks():
    manager.clear_finished_tasks()
    return {"ok": True}


@app.get("/api/history")
async def list_history(search: str = "", platform: str = "all", limit: int = 100):
    return {
        "items": db.get_history(search=search, platform=platform, limit=limit),
        "stats": db.get_stats(),
    }


@app.delete("/api/history/{item_id}")
async def delete_history_item(item_id: str):
    db.delete_history_item(item_id)
    return {"ok": True}


@app.delete("/api/history")
async def clear_history():
    db.clear_history()
    return {"ok": True}


@app.get("/api/settings")
async def get_settings():
    return db.get_settings()


@app.put("/api/settings")
async def update_settings(updates: Dict[str, Any]):
    new_settings = db.update_settings(updates)
    if "max_concurrent" in updates:
        manager.update_concurrency(int(new_settings["max_concurrent"]))
    return new_settings


def _pick_folder_dialog(initial_dir: str) -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        folder = filedialog.askdirectory(initialdir=initial_dir or str(Path.home()))
        root.destroy()
        return folder or ""
    except Exception:
        return ""


@app.post("/api/pick-folder")
async def pick_folder():
    settings = db.get_settings()
    folder = await asyncio.to_thread(_pick_folder_dialog, settings["download_dir"])
    if folder:
        db.update_settings({"download_dir": folder})
    return {"folder": folder}


@app.post("/api/open-file")
async def open_file(body: OpenFileBody):
    settings = db.get_settings()
    target = body.path or settings["download_dir"]
    if not target:
        raise HTTPException(status_code=400, detail="Yol belirtilmedi.")

    p = Path(target)
    if not p.exists():
        # Fallback to download directory if file was moved
        dl_dir = Path(settings["download_dir"])
        dl_dir.mkdir(parents=True, exist_ok=True)
        p = dl_dir

    try:
        if sys.platform == "win32":
            if body.reveal and p.is_file():
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                os.startfile(str(p))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)] if body.reveal else ["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p.parent if p.is_file() and body.reveal else p)])
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/update-ytdlp")
async def update_ytdlp():
    def _upgrade() -> str:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-U", "yt-dlp"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
        return proc.stdout.strip()

    try:
        out = await asyncio.to_thread(_upgrade)
        return {"ok": True, "output": out[-500:]}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# --- Launcher Helpers ---
def _find_free_port(start_port: int = 8765) -> int:
    for port in range(start_port, start_port + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start_port


def _open_desktop_window(url: str) -> None:
    time.sleep(0.9)
    if sys.platform == "win32":
        candidates = [
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
            shutil.which("msedge") or "",
            shutil.which("chrome") or "",
        ]
        for exe in candidates:
            if exe and os.path.exists(exe):
                try:
                    subprocess.Popen(
                        [exe, f"--app={url}", "--window-size=1220,820"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return
                except Exception:
                    pass
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Social Downloader Studio")
    parser.add_argument("--port", type=int, default=8765, help="Sunucu portu")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Sunucu adresi")
    parser.add_argument("--no-browser", action="store_true", help="Otomatik pencere açma")
    args = parser.parse_args()

    port = _find_free_port(args.port)
    url = f"http://{args.host}:{port}"

    print("=" * 56)
    print("  Social Downloader Studio — YouTube • TikTok • Instagram")
    print(f"  Arayüz adresi: {url}")
    print("  Kapatmak için Ctrl+C tuşlarına basın.")
    print("=" * 56)

    if not args.no_browser:
        threading.Thread(target=_open_desktop_window, args=(url,), daemon=True).start()

    uvicorn.run(app, host=args.host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
