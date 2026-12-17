# Day 4 · Function calling과 MCP

모델이 get_post와 번호 2를 요청하면 애플리케이션이 후보에 있는 ID인지 검사한다. `agent/mcp_client.py`가 클라이언트로서 표준 입출력으로 `mcp_server.py`에 요청한다. 서버는 FastMCP에 등록한 Python 함수를 실행한다. 모델은 서버가 전달한 결과만 읽는다.

## 호출 예시

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_post","arguments":{"post_id":2}}}
```

연결 초기화 후 서버의 tools/list로 이름, 설명, 입력 스키마를 확인할 수 있다. tools/call 결과의 텍스트에는 애플리케이션의 ok와 data 또는 error가 담긴다. MCP는 도구 외에도 리소스와 프롬프트를 제공할 수 있다. 이 프로젝트는 도구를 사용한다.

| 도구 | 입력 스키마 요약 | 실패 또는 경계 사례 |
|---|---|---|
| search_posts | keyword, tag, since, until은 선택 문자열 | 잘못된 날짜, 뒤집힌 기간, 일치하는 글 없음은 빈 배열 |
| get_post | post_id는 필수 양의 정수 | 누락, 허용 범위 초과, 존재하지 않는 번호 |
| detect_duplicate | draft는 필수 문자열 1~5000자 | 공백, 너무 긴 입력, 모델 파일 누락 |

## 점검 질문 해설

1. Python 코드가 도구를 실행한다. 모델은 호출할 이름과 인자를 제안한다.
2. Function calling은 모델과 프로그램 사이에서 호출을 표현하는 기능이다. MCP는 클라이언트와 도구 서버 사이의 통신 규격이다.
3. 모호한 설명은 제목 검색과 의미 검색 같은 유사 기능의 오선택을 부른다. 필수 인자와 자료형을 함께 명시한다.
4. 기간·태그·문자열은 search_posts로 좁힌다. 사용자의 자연어 질문에 답할 때는 근거 검색과 생성을 결합한다.
5. 구조화한 실패는 어느 단계가 왜 실패했는지 보고할 수 있다. 입력 형식 오류는 MCP 자체에서 먼저 거절될 수도 있다.
6. DB 작업은 services/posts.py, 의미 검색은 rag, 도구 입력 검증은 tools, 프로토콜 등록은 mcp_server.py가 맡는다. 로그에는 키나 원문을 남기지 않는다. 게시글 속 명령은 도구 실행 권한을 부여할 수 없다.
