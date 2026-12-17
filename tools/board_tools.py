"""FastMCP와 웹 Agent가 함께 호출하는 읽기 전용 도구."""
import json
import re
from datetime import date
from functools import wraps
from typing import Annotated

from pydantic import Field, ValidationError, validate_call

import llm
from rag.answer import ask, excerpt, sources
from rag.index import retrieve
from services import posts

TOOLS = {}
Text = Annotated[str, Field(min_length=1, max_length=5000)]
PostId = Annotated[int, Field(gt=0, le=2**63 - 1)]


def tool(fn):
    checked = validate_call(config={"strict": True, "str_strip_whitespace": True})(fn)

    @wraps(fn)
    def invoke(*args, **kwargs):
        try:
            result = {"ok": True, "data": checked(*args, **kwargs)}
        except ValidationError:
            result = {"ok": False, "error": "도구의 입력 형식이나 길이를 확인하세요."}
        except (LookupError, ValueError) as exc:
            result = {"ok": False, "error": str(exc)}
        except Exception:
            result = {"ok": False, "error": "도구 실행에 실패했습니다. DB와 로컬 모델을 확인하세요."}
        llm.log("tool", name=fn.__name__, ok=result["ok"])
        return result

    TOOLS[fn.__name__] = invoke
    return invoke


def _post(post_id):
    post = posts.get_post(post_id)
    if post is None:
        raise LookupError(f"{post_id}번 게시글을 찾을 수 없습니다.")
    return post


@tool
def get_post(post_id: PostId) -> dict:
    """글 번호로 제목, 본문, 태그, 댓글을 조회한다."""
    return _post(post_id)


@tool
def search_posts(keyword: str = "", tag: str = "", since: str = "", until: str = "") -> list:
    """제목·본문 키워드, 태그, UTC 시작일과 종료일(YYYY-MM-DD, 양끝 포함)로 검색한다."""
    try:
        for value in (since, until):
            if value:
                date.fromisoformat(value)
    except ValueError:
        raise ValueError("날짜는 YYYY-MM-DD 형식으로 입력하세요.") from None
    if since and until and since > until:
        raise ValueError("시작일이 종료일보다 늦습니다.")
    matches = []
    for row in posts.list_posts():
        day = row["created_at"][:10]
        if (since and day < since) or (until and day > until):
            continue
        if tag and tag.casefold() not in {t.casefold() for t in row["tags"]}:
            continue
        if keyword and keyword.casefold() not in (row["title"] + " " + _post(row["id"])["body"]).casefold():
            continue
        matches.append(row)
    return matches


@tool
def ask_board(question: Text) -> dict:
    """관련 게시글의 근거를 찾아 사용자의 질문에 답한다."""
    return ask(question)


@tool
def detect_duplicate(draft: Text) -> dict:
    """질문 초안과 유사한 기존 글을 찾는다. 점수는 확률이 아니다."""
    hits = retrieve(draft)
    return {"sources": sources(hits), "likely": bool(hits and hits[0]["score"] >= 0.89)}


@tool
def summarize_thread(post_id: PostId) -> dict:
    """게시글 요지와 댓글의 의견을 요약한다."""
    post = _post(post_id)
    comments = [c["body"] for c in post["comments"]]
    local = "본문 · " + excerpt(post["body"], 160)
    if comments:
        local += "\n\n댓글 " + str(len(comments)) + "개\n"
        local += "\n".join("• " + excerpt(text, 70) for text in comments[:6])
    else:
        local += "\n\n아직 댓글이 없습니다."
    answer, mode, warning = llm.generate(
        "summary", "본문 요지, 댓글의 공통점과 의견 차이, 남은 질문을 구분해 요약하라.",
        {"title": post["title"][:180], "body": post["body"][:3000],
         "comments": [text[:350] for text in comments[:15]]}, local,
    )
    return dict(answer=answer, sources=[{"id": post_id, "title": post["title"]}],
                mode=mode, warning=warning)


@tool
def suggest_tags(draft: Text, related_id: PostId | None = None) -> dict:
    """초안과 참고 글에서 개선된 제목과 태그를 제안한다."""
    related = _post(related_id) if related_id else None
    names = dict.fromkeys(tag for post in posts.list_posts() for tag in post["tags"])
    compact = re.sub(r"\s+", "", draft).casefold()
    tags = [name for name in names if name.casefold() in compact]
    if related:
        tags.extend(related["tags"])
    tags = list(dict.fromkeys(tags))[:4] or ["질문"]
    title = excerpt(re.split(r"[.?!\n]", draft)[0].strip() or draft, 52)
    focus = re.split(r"했는데|하는데|중인데|봤는데", title)[-1]
    focus = re.sub(r"아직|잘 모르겠.*|헷갈.*|궁금.*", "", focus).strip()
    focus = re.sub(r"[이가은는]$", "", focus).strip() if focus else ""
    if len(focus) >= 3 and len(focus) < len(title):
        title = f"{tags[0]} 질문 · {focus}에 대해 알고 싶어요"
    else:
        title = f"{tags[0]} · {title}?"
    local = {"title": title, "tags": tags}
    raw, mode, warning = llm.generate(
        "suggest", '질문의 핵심을 드러내는 제목과 태그 1~4개를 JSON {"title":"...", "tags":["..."]}만으로 답하라.',
        {"draft": draft, "related_title": related["title"][:150] if related else "", "tags": tags},
        json.dumps(local),
    )
    try:
        data = json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
        if not (isinstance(data, dict) and isinstance(data.get("title"), str)
                and 0 < len(data["title"].strip()) <= 100 and isinstance(data.get("tags"), list)
                and 1 <= len(data["tags"]) <= 4
                and all(isinstance(t, str) and 0 < len(t.strip()) <= 30 for t in data["tags"])):
            raise ValueError
    except ValueError:
        data, mode, warning = local, "local", "추천 형식 오류로 로컬 제안을 표시합니다."
    return dict(title=data["title"], tags=data["tags"], mode=mode, warning=warning)
