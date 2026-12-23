"""MCP server whose write tool is guarded by @once.

pip install safe-agent-once fastmcp
python examples/mcp_server.py        # stdio transport
"""
import json
import os
import tempfile

from fastmcp import FastMCP

from safe_agent_once import AlreadyDone, OnceStore, once

mcp = FastMCP("notes-with-once")
# demo: notes live in memory, so the keys go in a temp file too. Use a fixed path in production.
store = OnceStore(os.path.join(tempfile.mkdtemp(), "demo.db"))
notes = []


@once(key=lambda channel, text: json.dumps(["post", channel, text]), ttl_sec=3600, store=store)
async def deliver(channel, text):
    notes.append((channel, text))  # call your chat API here
    return f"posted #{len(notes)}"


@mcp.tool
async def post_message(channel: str, text: str) -> str:
    """Post a message to a channel."""
    r = await deliver(channel, text)
    if isinstance(r, AlreadyDone):
        if r.pending:
            return "The first call has not finished. Do not report this as posted."
        return f"Already posted, not posted again. First result: {r.previous_result}"
    return r


if __name__ == "__main__":
    mcp.run()
