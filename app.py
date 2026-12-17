"""게시판 HTTP API."""

from flask import Flask, abort, jsonify, request
from werkzeug.exceptions import HTTPException

from db import init_db
from services import posts
from agent.runner import run
from rag.index import sync_index
from tools.board_tools import ask_board
import llm

app = Flask(__name__)
app.json.ensure_ascii = False
app.config["MAX_CONTENT_LENGTH"] = 128 * 1024
init_db()


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/status")
def status():
    left = llm.remaining()
    return jsonify(mode=llm.MODEL if left else "local", remaining=left, limit=llm.LIMIT,
                   enabled=llm.ENABLED)


def _refresh(post_id):
    # 쓰기는 이미 커밋됐다. 색인 실패 시 다음 검색에서 복구한다.
    try:
        sync_index(post_id)
    except Exception:
        llm.log("index_pending", post_id=post_id)


def _text(data, key, limit=5000):
    value = data.get(key)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        abort(400, description=f"{key} 항목에 1~{limit}자를 입력해 주세요.")
    return value.strip()


@app.post("/api/rag/ask")
def rag_ask():
    response = ask_board(_text(_read_object(), "question", 1000))
    if not response["ok"]:
        abort(503, description=response["error"])
    return jsonify(response["data"])


@app.post("/api/agent/run")
def agent_run():
    data = _read_object()
    action = data.get("action")
    if action not in (None, "detect_duplicate", "summarize_thread", "suggest_tags"):
        abort(400, description="지원하지 않는 요청입니다.")
    draft = _text(data, "draft") if "draft" in data else ""
    post_id = data.get("post_id")
    if post_id is not None and (type(post_id) is not int or not 0 < post_id < 2**63):
        abort(400, description="게시글 번호를 확인하세요.")
    return jsonify(run(_text(data, "message"), draft=draft, post_id=post_id, action=action))


@app.errorhandler(HTTPException)
def json_error(error):
    response = error.get_response()
    response.data = app.json.dumps({"error": error.description})
    response.content_type = "application/json"
    return response


def _read_object() -> dict:
    if not request.is_json:
        abort(415, description="Content-Type을 application/json으로 지정해 주세요.")
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, description="본문에 올바른 JSON 객체를 보내 주세요.")
    return data


@app.get("/api/posts")
def list_posts():
    return jsonify(posts.list_posts())


@app.get("/api/posts/<int(max=9223372036854775807):post_id>")
def get_post(post_id):
    post = posts.get_post(post_id)
    if post is None:
        abort(404, description="게시글을 찾을 수 없습니다.")
    return jsonify(post)


@app.post("/api/posts")
def create_post():
    data = _read_object()
    _text(data, "title", 120)
    _text(data, "body", 12000)
    tags = data.get("tags", [])
    if not isinstance(tags, list):
        abort(400, description="태그는 문자열 목록이어야 합니다.")
    try:
        post = posts.create_post(
            title=data.get("title"),
            body=data.get("body"),
            author=data.get("author", "익명"),
            tags=tags,
        )
    except ValueError as error:
        abort(400, description=str(error))
    _refresh(post["id"])
    return jsonify(post), 201


@app.post("/api/posts/<int(max=9223372036854775807):post_id>/comments")
def create_comment(post_id):
    data = _read_object()
    _text(data, "body", 2000)
    try:
        comment = posts.create_comment(
            post_id=post_id,
            author=data.get("author", "익명"),
            body=data.get("body"),
        )
    except ValueError as error:
        abort(400, description=str(error))
    if comment is None:
        abort(404, description="게시글을 찾을 수 없습니다.")
    _refresh(post_id)
    return jsonify(comment), 201


if __name__ == "__main__":
    app.run()
