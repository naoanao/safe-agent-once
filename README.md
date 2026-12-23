# safe-agent-once

**Stop your AI agent from sending the same email twice.**

One file, standard library only (`sqlite3`), Python 3.9+, MIT.
Add one decorator to any side-effecting tool: the second call with the same key
is skipped and gets the first call's result back.

```python
from safe_agent_once import once, AlreadyDone

@once(key=lambda to, subject, body: f"email:{to}:{subject}", ttl_sec=3600)
def send_email(to, subject, body):
    return mailer.send(to, subject, body)

send_email("client@example.com", "Invoice #42", "...")      # sends
r = send_email("client@example.com", "Invoice #42", "...")  # skipped
if isinstance(r, AlreadyDone):
    print("duplicate stopped, first result:", r.previous_result)
```

```text
$ python demo.py
1st call -> sent msg-001
2nd call -> AlreadyDone(key='email:client@example.com:Invoice #42', previous_result='sent msg-001')
emails actually sent: 1
```

## Why

Tool-calling agents retry. A timeout, a re-planned step or a second tool call can run
the same side effect twice: two invoices, two Slack posts, two bookings.
Writing "never do this twice" in the prompt does not stop it. A key that can be
claimed exactly once **before** acting does.

## How it works

| Situation | What happens |
|---|---|
| First call with a key | Claims the key (SQLite `UNIQUE` insert, no read-then-write race), runs, stores the result |
| Same key again within `ttl_sec` | Not run. Returns `AlreadyDone(key, previous_result)` (falsy) |
| The function raised | Key is released, so a retry can run |
| 20 threads at once | Exactly one runs (tested) |

Choose the key from **what the side effect is about**, not from a request id
(a retry gets a new request id): `email:{to}:{subject}`, `expense:{date}:{amount}:{vendor}`,
`post:{channel}:{hash(text)}`.

## Install

Copy `safe_agent_once.py` into your project (it has no dependencies), or:

```bash
pip install safe-agent-once
```

Storage defaults to `./safe_agent_once.db`. Set `SAFE_AGENT_ONCE_DB` or pass
`store=OnceStore("path/to.db")`.

## Tests

```bash
python -m pip install pytest
python -m pytest tests -q     # 7 passed
```

## Honest limits

- SQLite is for one machine. For several machines, put the same table in Postgres.
- It protects **your** side. If the other API accepts idempotency keys, pass the same key there too.
- It answers "don't run twice". It does not answer "should this run at all?" or
  "it crashed halfway, did it run?".

## When you need more: Safe AI Agent Pack

This free file is the duplicate guard taken out of a larger pack. The pack adds the
parts that need more than one decorator:

| | safe-agent-once (free) | [Safe AI Agent Pack](https://growl-ai.com/store/en?ref=gh-once#card-safe-agent) |
|---|---|---|
| Stop duplicate runs (`@once`) | Yes | Yes |
| Human approval before a risky action (signed, expiring Approve/Reject links in Slack or Discord) | – | Yes |
| Intent outbox: two workers never take the same job, crashed jobs come back, retries stop after `max_retries` | – | Yes |
| API-key audit: lists which keys in `.env` can spend money, delete or publish (values never read) | – | Yes |
| Tests | 7 | 18 (incl. two-worker races, forged and expired links, end-to-end approval server) |
| License | MIT | Commercial, one-time ($69 / ¥9,800) |

Also free: [safe-agent-mcp](https://github.com/naoanao/safe-agent-mcp), a read-only MCP server
that checks code for these patterns.

## License

MIT. Made by Nao.
