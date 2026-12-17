"""python -m seed 로 실행. 이미 불러온 글과 사용자 작성 글은 유지한다."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from db import get_connection, init_db
from rag.index import sync_index
from services.posts import _set_tags


def load():
    init_db()
    records = json.loads(Path(__file__).with_name("seed_posts.json").read_text(encoding="utf8"))
    now = datetime.now(timezone.utc)
    count = 0
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        for i, record in enumerate(records):
            key = f"jungle-{i + 1}"
            if conn.execute("SELECT 1 FROM seed_entries WHERE seed_key=?", (key,)).fetchone():
                continue
            when = now - timedelta(hours=2 + i * 10)
            post_id = conn.execute(
                "INSERT INTO posts(title,body,author,created_at) VALUES(?,?,?,?)",
                (record["title"], record["body"], record["author"], when.strftime("%Y-%m-%d %H:%M:%S"))
            ).lastrowid
            _set_tags(conn, post_id, record["tags"])
            for j, body in enumerate(record["comments"]):
                date = when + timedelta(minutes=(j + 1) * 9)
                conn.execute("INSERT INTO comments(post_id,author,body,created_at) VALUES(?,?,?,?)",
                             (post_id, records[(i+j+1) % len(records)]["author"], body,
                              date.strftime("%Y-%m-%d %H:%M:%S")))
            conn.execute("INSERT INTO seed_entries VALUES(?,?)", (key, post_id))
            count += 1
    print(f"Added {count} posts. Indexed {sync_index()} posts.")


if __name__ == "__main__":
    load()
