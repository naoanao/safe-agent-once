import asyncio
import threading

import pytest

from safe_agent_once import AlreadyDone, OnceStore, once


@pytest.fixture
def store(tmp_path):
    return OnceStore(tmp_path / "once.db")


def test_second_call_is_skipped_and_gets_first_result(store):
    sent = []

    @once(key=lambda to, subject: f"email:{to}:{subject}", store=store)
    def send(to, subject):
        sent.append((to, subject))
        return "msg-001"

    assert send("a@example.com", "Invoice #42") == "msg-001"
    second = send("a@example.com", "Invoice #42")
    assert isinstance(second, AlreadyDone)
    assert second.previous_result == "msg-001"
    assert not second
    assert sent == [("a@example.com", "Invoice #42")]

    @once(key=lambda to: f"async-email:{to}", store=store)
    async def send_async(to):
        await asyncio.sleep(0)
        sent.append(to)
        return "msg-002"

    async def both():
        return await send_async("b@example.com"), await send_async("b@example.com")

    first, second = asyncio.run(both())
    assert first == "msg-002"
    assert isinstance(second, AlreadyDone) and second.previous_result == "msg-002"
    assert sent.count("b@example.com") == 1


def test_different_key_runs(store):
    calls = []

    @once(key=lambda n: f"job:{n}", store=store)
    def job(n):
        calls.append(n)

    job(1)
    job(2)
    assert calls == [1, 2]


def test_failure_releases_key_so_retry_runs(store):
    attempts = []

    @once(key=lambda: "flaky", store=store)
    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("smtp timeout")
        return "ok"

    with pytest.raises(RuntimeError):
        flaky()
    assert flaky() == "ok"
    assert isinstance(flaky(), AlreadyDone)
    assert len(attempts) == 2

    @once(key=lambda: "flaky-async", store=store)
    async def flaky_async():
        attempts.append(1)
        if len(attempts) == 3:
            raise RuntimeError("smtp timeout")
        return "ok"

    with pytest.raises(RuntimeError):
        asyncio.run(flaky_async())
    assert asyncio.run(flaky_async()) == "ok"

    # README "Honest limits": a timeout returned as UNKNOWN keeps the key, sync and async
    arrived = []

    @once(key=lambda: "slow", store=store)
    def slow():
        try:
            arrived.append("sync")
            raise TimeoutError
        except TimeoutError:
            return "UNKNOWN"

    @once(key=lambda: "slow-async", store=store)
    async def slow_async():
        try:
            arrived.append("async")
            await asyncio.wait_for(asyncio.sleep(5), 0.01)
        except asyncio.TimeoutError:
            return "UNKNOWN"

    assert slow() == "UNKNOWN" and slow().previous_result == "UNKNOWN"
    assert asyncio.run(slow_async()) == "UNKNOWN"
    assert asyncio.run(slow_async()).previous_result == "UNKNOWN"
    assert arrived == ["sync", "async"]


def test_twenty_threads_only_one_runs(store):
    ran = []
    lock = threading.Lock()

    @once(key=lambda: "race", store=store)
    def act():
        with lock:
            ran.append(1)
        return "done"

    threads = [threading.Thread(target=act) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(ran) == 1


def test_ttl_expiry_allows_run_again(store, monkeypatch):
    import safe_agent_once as m

    now = [1000.0]
    monkeypatch.setattr(m.time, "time", lambda: now[0])
    calls = []

    @once(key=lambda: "daily", ttl_sec=60, store=store)
    def daily():
        calls.append(1)

    daily()
    skipped = daily()
    assert isinstance(skipped, AlreadyDone) and not skipped.pending  # finished, returned None
    now[0] += 61
    daily()
    assert len(calls) == 2

    # a call that outlives its ttl cannot release or overwrite the claim that replaced it
    runs = []

    @once(key=lambda: "slow", ttl_sec=60, store=store)
    def slow():
        runs.append(1)
        if len(runs) == 1:
            during = slow()         # duplicate while the first call is still running
            assert during.pending and during.previous_result is None
            now[0] += 61
            assert slow() == "second"
            raise RuntimeError("the first call fails late")
        return "second"

    with pytest.raises(RuntimeError):
        slow()
    assert slow().previous_result == "second" and len(runs) == 2


def test_empty_key_rejected(store):
    with pytest.raises(ValueError):
        store.claim("")


def test_survives_new_store_object_same_file(tmp_path):
    path = tmp_path / "shared.db"
    calls = []

    @once(key=lambda: "k", store=OnceStore(path))
    def first():
        calls.append(1)

    @once(key=lambda: "k", store=OnceStore(path))
    def second_process_like():
        calls.append(2)

    first()
    assert isinstance(second_process_like(), AlreadyDone)
    assert calls == [1]
