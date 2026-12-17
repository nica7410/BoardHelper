"""본문 조회는 실제 stdio MCP 경계를 거친다. 다른 도구는 같은 프로세스에서 실행한다."""
import asyncio
import json
import sys
from pathlib import Path

import db

SERVER = Path(__file__).resolve().parents[1] / "mcp_server.py"


async def read_post(post_id):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(
        command=sys.executable, args=[str(SERVER)],
        env={"BOARD_DB": str(db.DB_PATH), "GEMINI_ENABLED": "0", "PYTHONUTF8": "1"},
    )
    async with stdio_client(server) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            reply = await session.call_tool("get_post", {"post_id": post_id})
            if reply.isError or not reply.content:
                raise ValueError("MCP get_post failed")
            result = json.loads(reply.content[0].text)
            if result.get("ok") and result["data"]["id"] != post_id:
                raise ValueError("Unexpected post ID")
            return result


def get_post(post_id):
    try:
        return asyncio.run(asyncio.wait_for(read_post(post_id), timeout=15))
    except Exception:
        return {"ok": False, "error": "MCP 서버에서 게시글을 읽지 못했습니다. 서버 연결을 확인하세요."}
