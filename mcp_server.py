"""stdio MCP 서버. 프로토콜 외의 로그는 stdout에 쓰지 않는다."""
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

import db
from tools.board_tools import TOOLS

mcp = FastMCP("BoardHelper")
for function in TOOLS.values():
    mcp.add_tool(function, structured_output=False)

if __name__ == "__main__":
    if os.getenv("BOARD_DB"):
        db.DB_PATH = Path(os.environ["BOARD_DB"])
    db.init_db()
    mcp.run(transport="stdio")
