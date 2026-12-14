import asyncio
import os
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yt_dlp
from yt_dlp.utils import download_range_func

from database import Database


class DownloadCancelled(Exception):
    pass


def detect_platform(url: str) -> str:
    u = (url or "").lower()
    if any(d in u for d in ("youtube.com", "youtu.be", "music.youtube.com")):
        return "youtube"
    if any(d in u for d in ("tiktok.com", "vm.tiktok.com", "vt.tiktok.com")):
        return "tiktok"
    if any(d in u for d in ("instagram.com", "instagr.am")):
        return "instagram"
    return "other"


def parse_timestamp_to_seconds(ts: Optional[str]) -> Optional[float]:
    if not ts:
        return None
    ts = ts.strip()
    if not ts:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", ts):
        return float(ts)
    parts = ts.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None


def get_ffmpeg_path() -> Optional[str]:
    return shutil.which("ffmpeg")


@dataclass
class DownloadRequest:
    url: str
    mode: str = "video"  # "video" | "audio"
    video_quality: str = "1080"  # "best" | "2160" | "1440" | "1080" | "720" | "480" | "360"
    video_format: str = "mp4"  # "mp4" | "mkv" | "webm"
    audio_format: str = "mp3"  # "mp3" | "m4a" | "wav" | "flac" | "opus"
    audio_quality: str = "320"  # "320" | "256" | "192" | "128"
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


@dataclass
class DownloadTask:
    id: str
    url: str
    platform: str
    mode: str
    format_label: str
    title: str = "Hazırlanıyor..."
    uploader: str = ""
    thumbnail: str = ""
    duration: int = 0
    status: str = "queued"  # queued | fetching | downloading | processing | completed | failed | cancelled
    progress: float = 0.0
    speed: float = 0.0
    eta: Optional[int] = None
    downloaded_bytes: int = 0
    total_bytes: int = 0
    file_path: str = ""
    error_message: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    options: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("options", None)
        d["file_exists"] = bool(self.file_path and os.path.exists(self.file_path))
        return d


class DownloadManager:
    def __init__(self, db: Database):
        self.db = db
        self.tasks: Dict[str, DownloadTask] = {}
        self._cancel_flags: Dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._broadcaster: Optional[Callable[[Dict[str, Any]], Any]] = None
        settings = self.db.get_settings()
        self._max_workers = max(1, min(6, int(settings.get("max_concurrent", 3))))
        self._executor = ThreadPoolExecutor(max_workers=self._max_workers)
        self._last_broadcast: Dict[str, float] = {}

    def attach_event_loop(
        self, loop: asyncio.AbstractEventLoop, broadcaster: Callable[[Dict[str, Any]], Any]
    ) -> None:
        self._loop = loop
        self._broadcaster = broadcaster

    def update_concurrency(self, max_workers: int) -> None:
        max_workers = max(1, min(6, int(max_workers)))
        if max_workers != self._max_workers:
            self._max_workers = max_workers
            old_executor = self._executor
            self._executor = ThreadPoolExecutor(max_workers=self._max_workers)
            old_executor.shutdown(wait=False)

    def _emit(self, event_type: str, payload: Dict[str, Any], throttle_key: Optional[str] = None) -> None:
        if throttle_key:
            now = time.monotonic()
            if now - self._last_broadcast.get(throttle_key, 0.0) < 0.12:
                return
            self._last_broadcast[throttle_key] = now

        if self._loop and self._broadcaster:
            msg = {"type": event_type, "data": payload}
            try:
                asyncio.run_coroutine_threadsafe(self._broadcaster(msg), self._loop)
            except Exception:
                pass

    def _apply_common_opts(self, opts: Dict[str, Any], settings: Dict[str, Any], cookies_override: Optional[str] = None) -> None:
        ffmpeg_path = get_ffmpeg_path()
        if ffmpeg_path:
            opts["ffmpeg_location"] = str(Path(ffmpeg_path).parent)

        cookies_browser = cookies_override if cookies_override is not None else settings.get("cookies_browser", "none")
        if cookies_browser and cookies_browser != "none":
            opts["cookiesfrombrowser"] = (cookies_browser,)

        proxy = (settings.get("proxy") or "").strip()
        if proxy:
            opts["proxy"] = proxy

    def analyze_url(self, url: str, cookies_browser: Optional[str] = None) -> Dict[str, Any]:
        url = url.strip()
        platform = detect_platform(url)
        settings = self.db.get_settings()

        ydl_opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": "in_playlist",
            "ignoreerrors": True,
            "socket_timeout": 20,
        }
        self._apply_common_opts(ydl_opts, settings, cookies_override=cookies_browser)

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        if not info:
            raise ValueError("Bağlantı analiz edilemedi. URL'yi kontrol edin veya tarayıcı çerezlerini etkinleştirin.")

        # Playlist / multi-item detection
        if info.get("_type") == "playlist" and info.get("entries"):
            entries = []
            for idx, entry in enumerate(info.get("entries") or []):
                if not entry:
                    continue
                entry_url = entry.get("url") or entry.get("webpage_url") or ""
                if entry_url and not entry_url.startswith("http") and platform == "youtube":
                    entry_url = f"https://www.youtube.com/watch?v={entry_url}"
                thumb = entry.get("thumbnail") or ""
                if not thumb and entry.get("thumbnails"):
                    thumb = entry["thumbnails"][-1].get("url", "")
                entries.append(
                    {
                        "index": idx + 1,
                        "id": entry.get("id") or str(idx),
                        "title": entry.get("title") or f"Video {idx + 1}",
                        "url": entry_url,
                        "duration": int(entry.get("duration") or 0),
                        "uploader": entry.get("uploader") or entry.get("channel") or info.get("uploader") or "",
                        "thumbnail": thumb,
                    }
                )
            return {
                "is_playlist": True,
                "platform": platform,
                "url": url,
                "title": info.get("title") or "Oynatma Listesi",
                "uploader": info.get("uploader") or info.get("channel") or "",
                "thumbnail": (entries[0]["thumbnail"] if entries else ""),
                "count": len(entries),
                "entries": entries[:200],
            }

        # Single media
        formats = info.get("formats") or []
        heights_set = set()
        size_by_height: Dict[int, int] = {}
        best_audio_size = 0

        for f in formats:
            vcodec = f.get("vcodec")
            acodec = f.get("acodec")
            fsize = f.get("filesize") or f.get("filesize_approx") or 0
            if vcodec == "none" and acodec and acodec != "none":
                if fsize > best_audio_size:
                    best_audio_size = fsize
            h = f.get("height")
            if h and vcodec and vcodec != "none":
                heights_set.add(int(h))
                if fsize > size_by_height.get(int(h), 0):
                    size_by_height[int(h)] = fsize

        standard_tiers = [2160, 1440, 1080, 720, 480, 360]
        available_qualities = []
        max_h = max(heights_set) if heights_set else 0
        for tier in standard_tiers:
            matching = [h for h in heights_set if abs(h - tier) <= 80]
            if matching or (tier == 1080 and max_h >= 1000):
                closest = min(matching, key=lambda x: abs(x - tier)) if matching else tier
                est = size_by_height.get(closest, 0)
                if est > 0 and best_audio_size > 0:
                    est += best_audio_size
                available_qualities.append({"height": tier, "label": f"{tier}p", "estimated_size": est})

        subtitles = sorted(set(list((info.get("subtitles") or {}).keys()) + list((info.get("automatic_captions") or {}).keys())))

        thumb = info.get("thumbnail") or ""
        if not thumb and info.get("thumbnails"):
            thumb = info["thumbnails"][-1].get("url", "")

        return {
            "is_playlist": False,
            "platform": platform,
            "url": info.get("webpage_url") or url,
            "id": info.get("id") or "",
            "title": info.get("title") or "Bilinmeyen Medya",
            "uploader": info.get("uploader") or info.get("channel") or info.get("creator") or "",
            "duration": int(info.get("duration") or 0),
            "view_count": int(info.get("view_count") or 0),
            "like_count": int(info.get("like_count") or 0),
            "upload_date": info.get("upload_date") or "",
            "thumbnail": thumb,
            "available_qualities": available_qualities,
            "max_height": max_h,
            "subtitles": subtitles[:30],
            "has_turkish_sub": "tr" in subtitles,
            "has_english_sub": "en" in subtitles,
        }

    def enqueue(self, req: DownloadRequest) -> DownloadTask:
        settings = self.db.get_settings()
        task_id = uuid.uuid4().hex[:12]
        platform = detect_platform(req.url)

        if req.mode == "audio":
            fmt_label = f"{req.audio_format.upper()} • {req.audio_quality}kbps"
        else:
            q_label = "En İyi" if req.video_quality == "best" else f"{req.video_quality}p"
            fmt_label = f"{req.video_format.upper()} • {q_label}"

        if req.clip_start or req.clip_end:
            fmt_label += f" • ✂ {req.clip_start or '0:00'}-{req.clip_end or 'son'}"

        task = DownloadTask(
            id=task_id,
            url=req.url.strip(),
            platform=platform,
            mode=req.mode,
            format_label=fmt_label,
            title=req.title_hint or "Bilgi alınıyor...",
            uploader=req.uploader_hint or "",
            thumbnail=req.thumbnail_hint or "",
            duration=int(req.duration_hint or 0),
            status="queued",
            options=asdict(req),
        )

        cancel_event = threading.Event()
        with self._lock:
            self.tasks[task_id] = task
            self._cancel_flags[task_id] = cancel_event

        self._emit("task_update", task.to_dict())
        self._executor.submit(self._run_download, task_id, req, settings, cancel_event)
        return task

    def cancel_task(self, task_id: str) -> bool:
        with self._lock:
            ev = self._cancel_flags.get(task_id)
            task = self.tasks.get(task_id)
        if not task:
            return False
        if ev:
            ev.set()
        if task.status == "queued":
            task.status = "cancelled"
            task.error_message = "Kullanıcı tarafından iptal edildi."
            self._emit("task_update", task.to_dict())
            self._save_to_history(task)
        return True

    def remove_task(self, task_id: str) -> None:
        with self._lock:
            self.tasks.pop(task_id, None)
            self._cancel_flags.pop(task_id, None)
        self._emit("task_removed", {"id": task_id})

    def clear_finished_tasks(self) -> None:
        with self._lock:
            finished_ids = [
                tid for tid, t in self.tasks.items() if t.status in ("completed", "failed", "cancelled")
            ]
            for tid in finished_ids:
                self.tasks.pop(tid, None)
                self._cancel_flags.pop(tid, None)
        self._emit("tasks_cleared", {"ids": finished_ids})

    def get_all_tasks(self) -> List[Dict[str, Any]]:
        with self._lock:
            tasks = list(self.tasks.values())
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return [t.to_dict() for t in tasks]

    def _save_to_history(self, task: DownloadTask) -> None:
        file_size = task.total_bytes
        if task.file_path and os.path.exists(task.file_path):
            try:
                file_size = os.path.getsize(task.file_path)
            except OSError:
                pass
        self.db.add_history(
            {
                "id": task.id,
                "url": task.url,
                "title": task.title,
                "uploader": task.uploader,
                "platform": task.platform,
                "thumbnail": task.thumbnail,
                "mode": task.mode,
                "format_label": task.format_label,
                "file_path": task.file_path,
                "file_size": file_size,
                "duration": task.duration,
                "status": task.status,
                "error_message": task.error_message,
                "created_at": task.created_at,
            }
        )

    def _run_download(
        self,
        task_id: str,
        req: DownloadRequest,
        settings: Dict[str, Any],
        cancel_event: threading.Event,
    ) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        if cancel_event.is_set():
            task.status = "cancelled"
            self._emit("task_update", task.to_dict())
            return

        download_dir = Path(req.download_dir or settings["download_dir"])
        download_dir.mkdir(parents=True, exist_ok=True)

        filename_template = settings.get("filename_template") or "%(title)s.%(ext)s"
        outtmpl = str(download_dir / filename_template)

        embed_thumb = settings["embed_thumbnail"] if req.embed_thumbnail is None else req.embed_thumbnail
        embed_meta = settings["embed_metadata"] if req.embed_metadata is None else req.embed_metadata
        use_sponsorblock = settings["sponsorblock"] if req.sponsorblock is None else req.sponsorblock

        final_filepath_holder: Dict[str, str] = {"path": ""}

        def progress_hook(d: Dict[str, Any]) -> None:
            if cancel_event.is_set():
                raise DownloadCancelled("Kullanıcı tarafından iptal edildi.")
            status = d.get("status")
            if status == "downloading":
                task.status = "downloading"
                downloaded = d.get("downloaded_bytes") or 0
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                task.downloaded_bytes = int(downloaded)
                if total:
                    task.total_bytes = int(total)
                    task.progress = round(min(99.5, (downloaded / total) * 100.0), 1)
                else:
                    pct_str = re.sub(r"\x1b\[[0-9;]*m", "", str(d.get("_percent_str") or "0")).replace("%", "").strip()
                    try:
                        task.progress = round(float(pct_str), 1)
                    except ValueError:
                        pass
                task.speed = float(d.get("speed") or 0.0)
                eta_val = d.get("eta")
                task.eta = int(eta_val) if eta_val is not None else None
                self._emit("task_update", task.to_dict(), throttle_key=task_id)
            elif status == "finished":
                task.status = "processing"
                task.progress = 99.5
                task.speed = 0.0
                task.eta = 0
                if d.get("filename"):
                    final_filepath_holder["path"] = d["filename"]
                self._emit("task_update", task.to_dict())

        def postprocessor_hook(d: Dict[str, Any]) -> None:
            if cancel_event.is_set():
                raise DownloadCancelled("Kullanıcı tarafından iptal edildi.")
            if d.get("status") == "finished":
                info_dict = d.get("info_dict") or {}
                fp = info_dict.get("filepath") or info_dict.get("_filename")
                if fp and os.path.exists(fp):
                    final_filepath_holder["path"] = fp

        postprocessors: List[Dict[str, Any]] = []
        ydl_opts: Dict[str, Any] = {
            "outtmpl": outtmpl,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "restrictfilenames": False,
            "windowsfilenames": True,
            "retries": 5,
            "fragment_retries": 5,
            "concurrent_fragment_downloads": 4,
        }
        self._apply_common_opts(ydl_opts, settings, cookies_override=req.cookies_browser)

        # Format selection
        if req.mode == "audio":
            ydl_opts["format"] = "bestaudio/best"
            postprocessors.append(
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": req.audio_format,
                    "preferredquality": req.audio_quality,
                }
            )
            if embed_meta:
                postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
            if embed_thumb and req.audio_format in ("mp3", "m4a", "flac", "opus"):
                ydl_opts["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
        else:
            q = req.video_quality
            vfmt = req.video_format
            if q == "best":
                if vfmt == "mp4":
                    ydl_opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
                else:
                    ydl_opts["format"] = "bestvideo+bestaudio/best"
            else:
                if vfmt == "mp4":
                    ydl_opts["format"] = (
                        f"bestvideo[height<={q}][ext=mp4]+bestaudio[ext=m4a]/"
                        f"bestvideo[height<={q}]+bestaudio/best[height<={q}]/best"
                    )
                else:
                    ydl_opts["format"] = f"bestvideo[height<={q}]+bestaudio/best[height<={q}]/best"
            ydl_opts["merge_output_format"] = vfmt
            if embed_meta:
                postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
            if embed_thumb and vfmt in ("mp4", "mkv"):
                ydl_opts["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})

        # Subtitles
        if req.download_subtitles and req.mode == "video":
            langs = [l.strip() for l in (req.subtitle_langs or "tr,en").split(",") if l.strip()]
            ydl_opts["writesubtitles"] = True
            ydl_opts["writeautomaticsub"] = True
            ydl_opts["subtitleslangs"] = langs or ["tr", "en"]
            ydl_opts["subtitlesformat"] = "srt/best"
            postprocessors.append({"key": "FFmpegSubtitlesConvertor", "format": "srt"})
            if req.embed_subtitles:
                postprocessors.append({"key": "FFmpegEmbedSubtitle"})

        # SponsorBlock (YouTube)
        if use_sponsorblock and task.platform == "youtube":
            cats = ["sponsor", "selfpromo", "interaction"]
            postprocessors.append({"key": "SponsorBlock", "categories": cats, "when": "after_filter"})
            postprocessors.append(
                {
                    "key": "ModifyChapters",
                    "remove_sponsor_segments": set(cats),
                    "force_keyframes": False,
                }
            )

        # Clip Trimmer
        start_sec = parse_timestamp_to_seconds(req.clip_start)
        end_sec = parse_timestamp_to_seconds(req.clip_end)
        if start_sec is not None or end_sec is not None:
            s_val = start_sec if start_sec is not None else 0.0
            e_val = end_sec if end_sec is not None else float("inf")
            if e_val > s_val:
                ydl_opts["download_ranges"] = download_range_func(None, [(s_val, e_val)])
                ydl_opts["force_keyframes_at_cuts"] = True

        if postprocessors:
            ydl_opts["postprocessors"] = postprocessors

        try:
            task.status = "fetching"
            self._emit("task_update", task.to_dict())

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(req.url, download=True)

            if info:
                task.title = info.get("title") or task.title
                task.uploader = info.get("uploader") or info.get("channel") or task.uploader
                task.duration = int(info.get("duration") or task.duration or 0)
                if info.get("thumbnail"):
                    task.thumbnail = info["thumbnail"]
                req_dls = info.get("requested_downloads") or []
                if req_dls and req_dls[0].get("filepath"):
                    final_filepath_holder["path"] = req_dls[0]["filepath"]

            # Verify final file path (handle audio extension swap if needed)
            fp = final_filepath_holder["path"]
            if fp and not os.path.exists(fp) and req.mode == "audio":
                candidate = str(Path(fp).with_suffix(f".{req.audio_format}"))
                if os.path.exists(candidate):
                    fp = candidate
            if fp and not os.path.exists(fp) and req.mode == "video":
                candidate = str(Path(fp).with_suffix(f".{req.video_format}"))
                if os.path.exists(candidate):
                    fp = candidate

            task.file_path = fp
            if fp and os.path.exists(fp):
                task.total_bytes = os.path.getsize(fp)
                task.downloaded_bytes = task.total_bytes

            task.status = "completed"
            task.progress = 100.0
            task.speed = 0.0
            task.eta = 0
            self._save_to_history(task)
            self._emit("task_update", task.to_dict())
            self._emit("history_updated", {})

        except DownloadCancelled:
            task.status = "cancelled"
            task.speed = 0.0
            task.eta = None
            task.error_message = "İndirme iptal edildi."
            self._save_to_history(task)
            self._emit("task_update", task.to_dict())
        except Exception as exc:
            msg = str(exc)
            # Clean ANSI escape codes from yt-dlp error strings
            msg = re.sub(r"\x1b\[[0-9;]*m", "", msg).strip()
            task.status = "failed"
            task.speed = 0.0
            task.eta = None
            task.error_message = msg[:300]
            self._save_to_history(task)
            self._emit("task_update", task.to_dict())
            self._emit("history_updated", {})
