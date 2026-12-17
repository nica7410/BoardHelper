"""자연어 요청을 분류하고, 도구 결과에 따라 다음 단계를 결정한다."""
import json
import re
from uuid import uuid4
from time import monotonic

import llm
from agent import mcp_client
from agent.review import Review, Verdict
from tools.board_tools import TOOLS

ACTIONS = {
    "ask_board": "게시판 질문에 답하거나 관련 정보를 찾는다.",
    "detect_duplicate": "초안을 올려도 될지, 비슷한 글이 있는지 점검한다.",
    "summarize_thread": "특정 게시글이나 댓글 흐름을 요약한다.",
    "suggest_tags": "글쓰기용 제목이나 태그를 추천한다.",
}
MAX_STEPS = 4


def classify(message):
    if re.search(r"요약|댓글.*(정리|흐름)|정리해.*댓글", message):
        return "summarize_thread"
    if re.search(r"중복|올려도|올릴까|비슷한 글|유사한 글|점검", message):
        return "detect_duplicate"
    if re.search(r"(제목|태그).*(추천|제안|작성|뽑|만들)|글쓰기", message):
        return "suggest_tags"
    return "ask_board"


def run(message, *, draft="", post_id=None, action=None):
    trace = uuid4().hex
    warnings = []
    if not action and llm.remaining() >= 2:
        try:
            action = llm.choose_tool(message, ACTIONS)
        except llm.GenerationError as exc:
            warnings.append(str(exc) + " 로컬 분류를 사용했습니다.")
    action = action or classify(message)
    content = draft or message
    match = re.search(r"(?:#\s*|게시글\s*)(\d{1,19})|(\d{1,19})\s*번", message)
    if match and post_id is None:
        post_id = int(match[1] or match[2])
    arguments = {
        "ask_board": {"question": message},
        "summarize_thread": {"post_id": post_id},
        "detect_duplicate": {"draft": content},
        "suggest_tags": {"draft": content},
    }
    name, args = action, arguments[action]
    result = dict(intent=action, tools=[], sources=[], mode="local", answer="", warnings=warnings)
    seen = set()
    review = None
    result["trace_id"] = trace
    llm.log("agent_start", trace=trace, intent=action)
    for step in range(MAX_STEPS):
        key = (name, json.dumps(args, sort_keys=True))
        if key in seen:
            warnings.append("같은 도구의 중복 호출을 차단했습니다.")
            break
        seen.add(key)
        result["tools"].append(name)
        started = monotonic()
        remote = name == "get_post"
        response = mcp_client.get_post(**args) if remote else TOOLS[name](**args)
        llm.log("agent_step", trace=trace, step=step + 1, tool=name, ok=response["ok"],
                transport="stdio" if remote else "python",
                post_id=args.get("post_id"), elapsed_ms=round((monotonic() - started) * 1000))
        if not response["ok"]:
            error = response["error"]
            if name == "get_post":
                result["answer"] = "관련 글은 찾았지만 상세 조회에 실패해 중복 판정을 보류했습니다."
                result.pop("likely", None)
            if name == "summarize_thread" and not post_id:
                error = "요약할 게시글 번호를 입력해 주세요. 예) 6번 댓글 요약"
            warnings.append(f"{name} 실행 실패 · {error}")
            break
        data = response["data"]
        if name == "detect_duplicate":
            result.update(data)
            result["answer"] = ("중복 가능성이 높습니다. 아래 글을 먼저 읽고 남은 질문은 댓글로 이어 보세요."
                                if data["likely"] else "뚜렷한 중복이 보이지 않습니다. 새 글로 올려도 좋겠습니다.")
            if data["sources"]:
                name, args = "get_post", {"post_id": data["sources"][0]["id"]}
                if llm.remaining() >= 2:
                    try:
                        review = Review(content, data["sources"])
                        args["post_id"] = review.decide()
                    except llm.GenerationError as exc:
                        review = None
                        warnings.append(str(exc) + " 검색 1위 글로 점검했습니다.")
            else:
                name, args = "suggest_tags", {"draft": content}
        elif name == "get_post":
            result.setdefault("related_excerpt", data["body"][:160])
            result.setdefault("read_ids", []).append(data["id"])
            if review:
                try:
                    decision = review.decide(data, last=step >= MAX_STEPS - 2 or llm.remaining() <= 1)
                    if isinstance(decision, Verdict):
                        advice = ("중복 가능성이 높습니다. 기존 글에 댓글로 이어 보세요."
                                  if decision.duplicate else "새 글로 작성해도 좋겠습니다.")
                        result.update(answer=advice + "\n" + decision.reason, mode=llm.MODEL,
                                      likely=decision.duplicate,
                                      suggestion={"title": decision.title, "tags": decision.tags})
                        llm.log("review_finish", trace=trace, read_ids=result["read_ids"],
                                duplicate=decision.duplicate)
                        break
                    name, args = "get_post", {"post_id": decision}
                    continue
                except llm.GenerationError as exc:
                    warnings.append(str(exc) + " 유사도 기준으로 점검했습니다.")
            name, args = "suggest_tags", {"draft": content, "related_id": data["id"]}
        else:
            if data.get("warning"):
                warnings.append(data.pop("warning"))
            if name == "suggest_tags":
                result["suggestion"] = {"title": data["title"], "tags": data["tags"]}
                result["mode"] = data["mode"]
                if not result["answer"]:
                    result["answer"] = "초안에 맞춘 제목과 태그입니다."
            else:
                result.update(data)
            break
    else:
        warnings.append("최대 도구 호출 횟수에 도달했습니다.")
    if warnings:
        result["answer"] = "\n".join(filter(None, [result["answer"], *warnings]))
    llm.log("agent_finish", trace=trace, tools=result["tools"], warnings=len(warnings))
    return result
