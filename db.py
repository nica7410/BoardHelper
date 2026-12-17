"""게시판 SQLite 연결과 테이블 초기화."""

import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).resolve().with_name("board.db")


def get_connection() -> sqlite3.Connection:
    """호출자가 사용 후 닫아야 하는 새 연결을 반환한다."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """기존 데이터를 유지하면서 없는 테이블과 인덱스를 만든다."""
    with closing(get_connection()) as conn:
        conn.executescript("""
            BEGIN;

            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                author TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY,
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                author TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS tags (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS post_tags (
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                PRIMARY KEY (post_id, tag_id)
            );

            CREATE INDEX IF NOT EXISTS idx_comments_post_id ON comments(post_id);
            CREATE INDEX IF NOT EXISTS idx_post_tags_tag_id ON post_tags(tag_id);

            CREATE TABLE IF NOT EXISTS chunks (
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                content TEXT NOT NULL,
                vector BLOB NOT NULL,
                fingerprint TEXT NOT NULL,
                PRIMARY KEY (post_id, position)
            );

            CREATE TABLE IF NOT EXISTS usage_daily (
                day TEXT PRIMARY KEY,
                attempts INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS seed_entries (
                seed_key TEXT PRIMARY KEY,
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE
            );

            COMMIT;
        """)


if __name__ == "__main__":
    init_db()
