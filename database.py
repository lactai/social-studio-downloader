import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "social_downloader.db"

DEFAULT_DOWNLOAD_DIR = str(Path.home() / "Downloads" / "SocialDownloader")

DEFAULT_SETTINGS: Dict[str, str] = {
    "download_dir": DEFAULT_DOWNLOAD_DIR,
    "default_mode": "video",
    "default_video_quality": "1080",
    "default_video_format": "mp4",
    "default_audio_format": "mp3",
    "default_audio_quality": "320",
    "max_concurrent": "3",
    "embed_thumbnail": "true",
    "embed_metadata": "true",
    "sponsorblock": "false",
    "cookies_browser": "none",
    "filename_template": "%(title)s.%(ext)s",
    "proxy": "",
    "auto_analyze": "true",
}


class Database:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS history (
                    id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    uploader TEXT DEFAULT '',
                    platform TEXT DEFAULT 'other',
                    thumbnail TEXT DEFAULT '',
                    mode TEXT DEFAULT 'video',
                    format_label TEXT DEFAULT '',
                    file_path TEXT DEFAULT '',
                    file_size INTEGER DEFAULT 0,
                    duration INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'completed',
                    error_message TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )
            conn.commit()

    def get_settings(self) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        raw = {row["key"]: row["value"] for row in rows}
        merged = {**DEFAULT_SETTINGS, **raw}
        return {
            "download_dir": merged["download_dir"],
            "default_mode": merged["default_mode"],
            "default_video_quality": merged["default_video_quality"],
            "default_video_format": merged["default_video_format"],
            "default_audio_format": merged["default_audio_format"],
            "default_audio_quality": merged["default_audio_quality"],
            "max_concurrent": int(merged["max_concurrent"]),
            "embed_thumbnail": merged["embed_thumbnail"].lower() == "true",
            "embed_metadata": merged["embed_metadata"].lower() == "true",
            "sponsorblock": merged["sponsorblock"].lower() == "true",
            "cookies_browser": merged["cookies_browser"],
            "filename_template": merged["filename_template"],
            "proxy": merged["proxy"],
            "auto_analyze": merged["auto_analyze"].lower() == "true",
        }

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            for key, value in updates.items():
                if key not in DEFAULT_SETTINGS:
                    continue
                if isinstance(value, bool):
                    str_val = "true" if value else "false"
                else:
                    str_val = str(value)
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (key, str_val),
                )
            conn.commit()
        return self.get_settings()

    def add_history(self, item: Dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO history (
                    id, url, title, uploader, platform, thumbnail, mode,
                    format_label, file_path, file_size, duration, status,
                    error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["id"],
                    item.get("url", ""),
                    item.get("title", "Bilinmeyen Medya"),
                    item.get("uploader", ""),
                    item.get("platform", "other"),
                    item.get("thumbnail", ""),
                    item.get("mode", "video"),
                    item.get("format_label", ""),
                    item.get("file_path", ""),
                    int(item.get("file_size") or 0),
                    int(item.get("duration") or 0),
                    item.get("status", "completed"),
                    item.get("error_message", ""),
                    item.get("created_at") or datetime.now().isoformat(timespec="seconds"),
                ),
            )
            conn.commit()

    def get_history(self, search: str = "", platform: str = "all", limit: int = 100) -> List[Dict[str, Any]]:
        query = "SELECT * FROM history WHERE 1=1"
        params: List[Any] = []
        if platform and platform != "all":
            query += " AND platform = ?"
            params.append(platform)
        if search:
            query += " AND (LOWER(title) LIKE ? OR LOWER(uploader) LIKE ? OR LOWER(url) LIKE ?)"
            pattern = f"%{search.lower()}%"
            params.extend([pattern, pattern, pattern])
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._lock, self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        items = []
        for row in rows:
            d = dict(row)
            d["file_exists"] = bool(d["file_path"] and os.path.exists(d["file_path"]))
            items.append(d)
        return items

    def delete_history_item(self, item_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM history WHERE id = ?", (item_id,))
            conn.commit()

    def clear_history(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM history")
            conn.commit()

    def get_stats(self) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM history WHERE status = 'completed'").fetchone()[0]
            total_size = conn.execute(
                "SELECT COALESCE(SUM(file_size), 0) FROM history WHERE status = 'completed'"
            ).fetchone()[0]
            by_platform = conn.execute(
                "SELECT platform, COUNT(*) as cnt FROM history WHERE status = 'completed' GROUP BY platform"
            ).fetchall()
        return {
            "total_downloads": total,
            "total_size": total_size,
            "by_platform": {r["platform"]: r["cnt"] for r in by_platform},
        }
