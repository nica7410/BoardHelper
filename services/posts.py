"""Flask와 AI 도구에서 공통으로 사용하는 게시글·댓글 처리 함수."""

from contextlib import closing

from db import get_connection


def _required(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field}에 빈 문자열을 사용할 수 없습니다.")
    return value.strip()


def _set_tags(conn, post_id: int, tags: list[str]) -> None:
    """게시글의 연결만 교체하고 다른 글과 공유하는 태그는 보존한다."""
    if not isinstance(tags, list):
        raise ValueError("태그는 문자열 목록이어야 합니다.")
    names = dict.fromkeys(_required(tag, "태그") for tag in tags)
    conn.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
    for name in names:
        conn.execute(
            "INSERT INTO tags(name) VALUES (?) ON CONFLICT(name) DO NOTHING",
            (name,),
        )
        conn.execute(
            "INSERT INTO post_tags(post_id, tag_id) SELECT ?, id FROM tags WHERE name = ?",
            (post_id, name),
        )


def list_posts() -> list[dict]:
    """본문과 댓글을 제외한 목록을 최신순으로 반환한다."""
    with closing(get_connection()) as conn:
        rows = conn.execute("""
            SELECT p.id, p.title, p.author, p.created_at, t.name AS tag,
                   (SELECT count(*) FROM comments c WHERE c.post_id=p.id) AS comment_count
            FROM posts AS p
            LEFT JOIN post_tags AS pt ON pt.post_id = p.id
            LEFT JOIN tags AS t ON t.id = pt.tag_id
            ORDER BY p.created_at DESC, p.id DESC, t.name
        """)
        posts = {}
        for row in rows:
            post_id = row["id"]
            if post_id not in posts:
                post = dict(row)
                del post["tag"]
                post["tags"] = []
                posts[post_id] = post
            if row["tag"] is not None:
                posts[post_id]["tags"].append(row["tag"])
        return list(posts.values())


def _get_post(conn, post_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if row is None:
        return None
    post = dict(row)
    tags = conn.execute("""
        SELECT t.name FROM tags AS t
        JOIN post_tags AS pt ON pt.tag_id = t.id
        WHERE pt.post_id = ? ORDER BY t.name
    """, (post_id,))
    post["tags"] = [tag["name"] for tag in tags]
    post["comments"] = _list_comments(conn, post_id)
    return post


def get_post(post_id: int) -> dict | None:
    """본문, 태그, 댓글을 함께 조회한다. 없는 글이면 None을 반환한다."""
    with closing(get_connection()) as conn:
        return _get_post(conn, post_id)


def create_post(title: str, body: str, author: str, tags: list[str] | None = None,
                *, created_at: str | None = None) -> dict:
    """시드 데이터는 created_at에 UTC 작성 시각을 지정할 수 있다."""
    with closing(get_connection()) as conn, conn:
        cursor = conn.execute("""
            INSERT INTO posts(title, body, author, created_at)
            VALUES (?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP))
        """, (_required(title, "제목"), _required(body, "본문"),
              _required(author, "작성자"), created_at))
        post_id = cursor.lastrowid
        if tags is not None:
            _set_tags(conn, post_id, tags)
        return _get_post(conn, post_id)


def update_post(post_id: int, title: str, body: str,
                tags: list[str] | None = None) -> dict | None:
    """태그를 생략하면 유지하고 빈 목록을 전달하면 모두 해제한다."""
    with closing(get_connection()) as conn, conn:
        cursor = conn.execute(
            "UPDATE posts SET title = ?, body = ? WHERE id = ?",
            (_required(title, "제목"), _required(body, "본문"), post_id),
        )
        if not cursor.rowcount:
            return None
        if tags is not None:
            _set_tags(conn, post_id, tags)
        return _get_post(conn, post_id)


def delete_post(post_id: int) -> bool:
    with closing(get_connection()) as conn, conn:
        return conn.execute("DELETE FROM posts WHERE id = ?", (post_id,)).rowcount > 0


def _list_comments(conn, post_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM comments WHERE post_id = ? ORDER BY created_at, id",
        (post_id,),
    )
    return [dict(row) for row in rows]


def list_comments(post_id: int) -> list[dict]:
    with closing(get_connection()) as conn:
        return _list_comments(conn, post_id)


def create_comment(post_id: int, author: str, body: str,
                   *, created_at: str | None = None) -> dict | None:
    """대상 게시글이 없으면 댓글을 저장하지 않고 None을 반환한다."""
    with closing(get_connection()) as conn, conn:
        cursor = conn.execute("""
            INSERT INTO comments(post_id, author, body, created_at)
            SELECT id, ?, ?, COALESCE(?, CURRENT_TIMESTAMP) FROM posts WHERE id = ?
        """, (_required(author, "작성자"), _required(body, "댓글"), created_at, post_id))
        if not cursor.rowcount:
            return None
        return dict(conn.execute(
            "SELECT * FROM comments WHERE id = ?", (cursor.lastrowid,)
        ).fetchone())


def update_comment(comment_id: int, body: str) -> dict | None:
    with closing(get_connection()) as conn, conn:
        cursor = conn.execute(
            "UPDATE comments SET body = ? WHERE id = ?",
            (_required(body, "댓글"), comment_id),
        )
        if not cursor.rowcount:
            return None
        return dict(conn.execute(
            "SELECT * FROM comments WHERE id = ?", (comment_id,)
        ).fetchone())


def delete_comment(comment_id: int) -> bool:
    with closing(get_connection()) as conn, conn:
        return conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,)).rowcount > 0
