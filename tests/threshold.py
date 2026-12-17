"""현재 게시판 기준으로 근거가 있는 질문과 없는 질문의 1위 점수를 비교한다."""
from rag.index import retrieve

RELATED = [
    "프로세스와 스레드 차이를 설명한 글을 찾아줘",
    "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?",
    "RAG chunk 크기와 overlap은 어떻게 정해?",
    "B+ 트리 리프를 연결하는 이유가 뭐야?",
    "TCP 연결은 왜 세 번에 걸쳐 맺나요?",
]
UNRELATED = [
    "목성의 위성 개수는 몇 개인가요?",
    "서울에서 제주까지 항공권 가격은?",
    "토마토 파스타 만드는 법을 알려줘",
    "화분에 물을 얼마나 자주 줘야 해?",
    "조선 시대 경복궁의 건축 양식은?",
]

if __name__ == "__main__":
    for question in RELATED + UNRELATED:
        top = retrieve(question, k=1, threshold=-1)[0]
        print(question, top["score"], top["id"])
