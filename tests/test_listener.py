import asyncio

import pytest
import websockets

from fake_server import FakeAP
from listener import APListener
from profiles import load_profile

GAME = "Pokemon Red and Blue"
BLINDS, REVERSE, CLEANSE = "Mutator: Blinds", "Mutator: Reverse Controls", "Mutator: Cleanse"
NAMES = [BLINDS, REVERSE, CLEANSE, "Other"]


async def until(cond, timeout=5):
    end = asyncio.get_event_loop().time() + timeout
    while not cond():
        assert asyncio.get_event_loop().time() < end, "timed out"
        await asyncio.sleep(0.02)


def make_listener(port, fired, state_dir, **kw):
    prof = load_profile(GAME, "games")
    return APListener(f"ws://127.0.0.1:{port}", "Jon", GAME, None, prof,
                      lambda n, p: fired.append((n, p["item"])), state_dir=str(state_dir), **kw)


def port_of(server):
    return server.sockets[0].getsockname()[1]


def test_end_to_end_and_no_replay_on_restart(tmp_path):
    async def run():
        fake = FakeAP(GAME, NAMES)
        async with websockets.serve(fake.handler, "127.0.0.1", 0) as server:
            fired = []
            await fake.push(BLINDS); await fake.push("Other")      # already waiting at connect time
            t = asyncio.create_task(make_listener(port_of(server), fired, tmp_path).run())
            await until(lambda: len(fired) == 1)
            await fake.push(REVERSE)                                   # arrives live
            await until(lambda: len(fired) == 2)
            t.cancel()
            assert fired == [("blinds", BLINDS), ("reverse_controls", REVERSE)]

            fired2 = []                                                 # 'restart': same state dir
            t2 = asyncio.create_task(make_listener(port_of(server), fired2, tmp_path).run())
            await asyncio.sleep(0.5)
            assert fired2 == []                                         # backlog not replayed
            await fake.push(CLEANSE)
            await until(lambda: len(fired2) == 1)
            t2.cancel()
            assert fired2 == [("cleanse", CLEANSE)]
    asyncio.run(run())


def test_items_before_datapackage(tmp_path):
    async def run():
        fake = FakeAP(GAME, NAMES, dp_last=True)
        async with websockets.serve(fake.handler, "127.0.0.1", 0) as server:
            fired = []
            await fake.push(REVERSE)
            t = asyncio.create_task(make_listener(port_of(server), fired, tmp_path).run())
            await until(lambda: len(fired) == 1)
            t.cancel()
    asyncio.run(run())


def test_skip_backlog(tmp_path):
    async def run():
        fake = FakeAP(GAME, NAMES)
        async with websockets.serve(fake.handler, "127.0.0.1", 0) as server:
            fired = []
            await fake.push(BLINDS)
            t = asyncio.create_task(make_listener(port_of(server), fired, tmp_path, skip_backlog=True).run())
            await asyncio.sleep(0.5)
            assert fired == []
            await fake.push(REVERSE)
            await until(lambda: len(fired) == 1)
            t.cancel()
    asyncio.run(run())


def test_mutators_can_be_fired_through_the_server_without_items(tmp_path):
    from send_mutator import send_mutator

    async def run():
        fake = FakeAP(GAME, NAMES)
        async with websockets.serve(fake.handler, "127.0.0.1", 0) as server:
            fired = []
            t = asyncio.create_task(make_listener(port_of(server), fired, tmp_path).run())
            await asyncio.sleep(0.5)                                     # listener is connected
            ok = await send_mutator(f"ws://127.0.0.1:{port_of(server)}", "Jon", GAME, None, "mutator: BLINDS")
            assert ok
            await until(lambda: len(fired) == 1)                         # name matching ignores case
            assert fired == [("blinds", BLINDS)]
            await send_mutator(f"ws://127.0.0.1:{port_of(server)}", "Jon", GAME, None, "Mutator: Nonsense")
            await asyncio.sleep(0.5)
            assert len(fired) == 1                                       # unknown names are ignored
            t.cancel()
    asyncio.run(run())


def test_profile_entries_the_server_cannot_send_are_reported(tmp_path, caplog):
    async def run():
        fake = FakeAP(GAME, ["Only Item"])                               # none of the profile's names exist
        async with websockets.serve(fake.handler, "127.0.0.1", 0) as server:
            fired = []
            t = asyncio.create_task(make_listener(port_of(server), fired, tmp_path).run())
            await asyncio.sleep(0.6)
            t.cancel()
    with caplog.at_level("INFO", logger="overlay.ap"):
        asyncio.run(run())
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "mutator(s) are not items" in text and "send_mutator.py" in text


def test_a_password_refusal_says_what_to_do():
    from listener import describe_refusal
    from send_mutator import send_mutator

    assert "--password" in describe_refusal(["InvalidPassword"])
    assert "--slot" in describe_refusal(["InvalidSlot"])
    assert "refused" in describe_refusal(["SomethingNew"])

    async def run():
        fake = FakeAP(GAME, NAMES, password="hunter2")
        async with websockets.serve(fake.handler, "127.0.0.1", 0) as server:
            url = f"ws://127.0.0.1:{port_of(server)}"
            with pytest.raises(RuntimeError, match="--password"):
                await send_mutator(url, "Jon", GAME, None, BLINDS)
            assert await send_mutator(url, "Jon", GAME, "hunter2", BLINDS)
    asyncio.run(run())


def test_connection_errors_are_explained():
    import socket
    from listener import describe_connection_error as d
    assert "nothing is listening" in d(ConnectionRefusedError(), "archipelago.gg:49621")
    assert "CURRENT address" in d(ConnectionRefusedError(), "archipelago.gg:49621")
    assert "can't find the host" in d(socket.gaierror(11001, "getaddrinfo failed"), "nope.example:1")
    assert "timed out" in d(TimeoutError(), "x:1")
    assert d(RuntimeError("the server refused the connection: InvalidPassword"), "x:1").startswith("the server refused")


def test_repeated_connection_failures_are_logged_once_then_occasionally(monkeypatch, caplog):
    import listener as listener_mod
    real_sleep = asyncio.sleep

    async def fast(_delay):
        await real_sleep(0)
    monkeypatch.setattr(listener_mod.asyncio, "sleep", fast)

    attempts = []

    async def run():
        l = make_listener(1, [], "state_unused")
        async def boom():
            attempts.append(1)
            if len(attempts) > 25:
                raise asyncio.CancelledError()
            raise ConnectionRefusedError()
        l._connect = boom
        with pytest.raises(asyncio.CancelledError):
            await l.run()
    with caplog.at_level("DEBUG", logger="overlay.ap"):
        asyncio.run(run())
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 3                                  # attempts 1, 10 and 20 out of 25
    assert "attempt 1," in warnings[0].getMessage() and "nothing is listening" in warnings[0].getMessage()