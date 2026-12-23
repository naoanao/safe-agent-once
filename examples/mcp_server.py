"""MCP server whose write tool is guarded by @once.

pip install safe-agent-once fastmcp
python examples/mcp_server.py        # stdio transport
"""
import os

from fastmcp import FastMCP

from safe_agent_once import AlreadyDone, OnceStore, once

mcp = FastMCP("notes-with-once")
store = OnceStore(os.environ.get("SAFE_AGENT_ONCE_DB", "safe_agent_once.db"))
notes = []


@once(key=lambda channel, text: f"post:{channel}:{text}", ttl_sec=3600, store=store)
async def deliver(channel, text):
    notes.append((channel, text))  # call your chat API here
    return f"posted #{len(notes)}"


@mcp.tool
async def post_message(channel: str, text: str) -> str:
    """Post a message to a channel."""
    r = await deliver(channel, text)
    if isinstance(r, AlreadyDone):
        return f"Already posted, not posted again. First result: {r.previous_result}"
    return r


if __name__ == "__main__":
    mcp.run()
