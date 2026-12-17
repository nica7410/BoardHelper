"""stdio MCP 서버. 프로토콜 외의 로그는 stdout에 쓰지 않는다."""
from mcp.server.fastmcp import FastMCP

from db import init_db
from tools.board_tools import TOOLS

mcp = FastMCP("BoardHelper")
for function in TOOLS.values():
    mcp.add_tool(function, structured_output=False)

if __name__ == "__main__":
    init_db()
    mcp.run(transport="stdio")
