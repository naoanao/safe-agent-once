"""LangChain / LangGraph tool guarded by @once.

pip install safe-agent-once langchain-core
python examples/langchain_tool.py
"""
import os
import tempfile

from langchain_core.tools import tool

from safe_agent_once import AlreadyDone, OnceStore, once

store = OnceStore(os.path.join(tempfile.mkdtemp(), "demo.db"))
outbox = []


@once(key=lambda to, subject, body: f"email:{to}:{subject}", store=store)
def deliver(to, subject, body):
    outbox.append((to, subject))  # call your mail API here
    return f"sent msg-{len(outbox):03d}"


@tool
def send_email(to: str, subject: str, body: str) -> str:
    """Send an email to a customer."""
    r = deliver(to, subject, body)
    if isinstance(r, AlreadyDone):
        if r.pending:
            return "The first call has not finished. Do not report this as sent."
        return f"Already sent, not sent again. First result: {r.previous_result}"
    return r


if __name__ == "__main__":
    call = {"to": "client@example.com", "subject": "Invoice #42", "body": "Hi"}
    print("1st tool call ->", send_email.invoke(call))
    print("2nd tool call ->", send_email.invoke(call))
    print("emails actually sent:", len(outbox))
