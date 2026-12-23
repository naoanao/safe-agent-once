"""Run: python demo.py  — shows the second identical email being stopped."""
import os
import tempfile

from safe_agent_once import AlreadyDone, OnceStore, once

store = OnceStore(os.path.join(tempfile.mkdtemp(), "demo.db"))
outbox = []


@once(key=lambda to, subject, body: f"email:{to}:{subject}", store=store)
def send_email(to, subject, body):
    outbox.append((to, subject))
    return f"sent msg-{len(outbox):03d}"


print("1st call ->", send_email("client@example.com", "Invoice #42", "Hi..."))
r = send_email("client@example.com", "Invoice #42", "Hi...")
print("2nd call ->", r)
assert isinstance(r, AlreadyDone)
print("emails actually sent:", len(outbox))
