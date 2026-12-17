"""질문과 일치하는 조각만 근거로 사용한다."""
import re

import llm
from rag.index import retrieve


def sources(hits):
    return [{key: hit[key] for key in ("id", "title", "score")} for hit in hits]


def excerpt(text, size=220):
    text = " ".join(text.split())
    if len(text) <= size:
        return text
    end = text.rfind(". ", 0, size)
    return text[:end + 1] if end > size // 3 else text[:size] + "…"


def ask(question):
    hits = retrieve(question)
    if not hits:
        return dict(answer="게시판에서 답변할 근거를 충분히 찾지 못했습니다. 다른 키워드로 질문해 주세요.",
                    sources=[], grounded=False, mode="local")
    hits = [hit for hit in hits if hit["score"] >= hits[0]["score"] - 0.035]
    fallback = "\n\n".join(
        f"[{hit['id']}] " + excerpt(hit['context'].split("\n", 2)[-1]) for hit in hits
    )
    answer, mode, warning = llm.generate(
        "rag", "자료만 근거로 답하고 문장에 [게시글번호] 형식으로 출처를 넣어라. "
        "근거가 없으면 정확히 '근거 부족'만 출력하라.",
        {"question": question, "evidence": hits}, fallback,
    )
    if answer.strip(" .") == "근거 부족":
        return dict(answer="게시판에 답변할 근거가 부족합니다.", sources=[], grounded=False, mode=mode)
    cited = set(re.findall(r"\[(\d+)\]", answer))
    if not cited or not cited.issubset({str(hit["id"]) for hit in hits}):
        answer, mode, warning = fallback, "local", "출처를 확인할 수 없어 원문을 표시합니다."
    return dict(answer=answer, sources=sources(hits), grounded=True, mode=mode, warning=warning)
