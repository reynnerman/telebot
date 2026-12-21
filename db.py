import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "playlists.db"


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS playlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                UNIQUE(user_id, name)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS playlist_tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                playlist_id INTEGER NOT NULL,
                track_id TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                url TEXT NOT NULL,
                UNIQUE(playlist_id, track_id),
                FOREIGN KEY(playlist_id) REFERENCES playlists(id) ON DELETE CASCADE
            )
            """
        )


def create_playlist(user_id: int, name: str) -> bool:
    clean_name = name.strip()
    if not clean_name:
        return False
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(
                "INSERT INTO playlists (user_id, name) VALUES (?, ?)",
                (user_id, clean_name),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def get_playlists(user_id: int) -> list[tuple[int, str]]:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT id, name FROM playlists WHERE user_id = ? ORDER BY name COLLATE NOCASE ASC",
            (user_id,),
        ).fetchall()
    return [(int(pid), str(name)) for pid, name in rows]


def add_track(
    playlist_id: int, track_id: str, title: str, artist: str, url: str
) -> bool:
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(
                """
                INSERT INTO playlist_tracks (playlist_id, track_id, title, artist, url)
                VALUES (?, ?, ?, ?, ?)
                """,
                (playlist_id, track_id, title, artist, url),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def get_tracks(playlist_id: int) -> list[tuple[str, str, str]]:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """
            SELECT title, artist, url
            FROM playlist_tracks
            WHERE playlist_id = ?
            ORDER BY id DESC
            """,
            (playlist_id,),
        ).fetchall()
    return [(str(t), str(a), str(u)) for t, a, u in rows]
