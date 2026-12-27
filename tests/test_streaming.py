"""A stream from a PC starts: the window, fewer watts until it ends, and nobody's own choice changed."""

import asyncio
import json
import shutil

import pytest

import main
from steamy import streaming
from test_charging import battery, port

PC = "/home/deck/.local/share/Steam/steamrt64/streaming_client"


@pytest.fixture
def sent(monkeypatch):
    out = []

    async def emit(*a):
        out.append(a)
    monkeypatch.setattr(main.decky, "emit", emit)
    return out


def asked(sent):
    return [a[1] for a in sent if a[0] == "stream_notice"]


def stream(w, *words):
    w.process(700, 50, "streaming_clien", *(words or (PC, "--gameid", "570")))


def ends(w):
    shutil.rmtree(w.root / "proc/700")


@pytest.mark.parametrize("words, expected", [
    ((PC,), True), (("./streaming_client",), True), (("moonlight", "stream", "PC", "Desktop"), True), (("steamlink",), True),
    (("bwrap", "--args", "40", "moonlight"), False), (("/usr/bin/grep", "streaming_client"), False), (("",), False),
])
def test_which_programs_count(world, words, expected):
    w = world()
    stream(w, *words)
    assert streaming.running(w.sys) is expected


def test_a_stream_that_breaks_off_is_the_same_one():
    s, out = streaming.Stream(), []
    for t in range(0, 100):
        there = 10 <= t < 30 or 38 <= t < 60      # eight seconds without it
        out.append((t, s.look(t, there)))
    assert [(t, n) for t, n in out if n] == [(14, "started"), (75, "over")]


def test_indie_until_the_stream_ends(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        await p.set_game_mode("aaa")
        await w.run(20)
        assert (await p.get_state())["stream"] == {"on": False, "offer": None} and not await p.ease_stream()
        saved = json.dumps(p.settings["sets"])
        stream(w)
        await w.run(60)
        assert asked(sent) == [{"name": "indie", "watts": 8}]                  # once
        assert p.now.power() == "aaa"                                          # nothing before somebody says yes
        assert await p.ease_stream()
        await w.run(20)
        st = await p.get_state()
        assert (st["eased"], st["eased_for"]) == ("indie", "stream") and st["stream"] == {"on": True, "offer": None}
        assert p.power.mode() == "low-power" and json.dumps(p.settings["sets"]) == saved
        # A charger that comes and goes has nothing to do with it.
        port(w.root)
        battery(w, flow=20, plugged=True)
        await w.run(20)
        port(w.root, online=0)
        battery(w)
        await w.run(20)
        assert p.eased == "indie"
        ends(w)
        await w.run(30)
        st = await p.get_state()
        assert st["eased"] is None and st["eased_for"] is None and p.now.power() == "aaa" and p.power.mode() == "performance"
        stream(w)                                                              # the next one asks again
        await w.run(15)
        assert len(asked(sent)) == 2
        await p._unload()
    asyncio.run(go())


def test_nothing_was_controlled_before(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        await w.run(5)
        before = p.power.mode(), p.power.rails()
        stream(w)
        await w.run(15)
        assert await p.ease_stream()
        await w.run(10)
        assert p.power.mode() == "low-power"
        ends(w)
        await w.run(40)
        assert (p.power.mode(), p.power.rails()) == before and p.now.parts() == set()
        await p._unload()
    asyncio.run(go())


def test_no_window_when_it_is_of_no_use(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        await p.set_game_mode("indie")
        stream(w)
        await w.run(20)
        assert not asked(sent) and (await p.get_state())["stream"]["offer"] is None
        # The panel offers it as soon as it is of use.
        await p.set_game_mode("full")
        assert (await p.get_state())["stream"]["offer"] and not asked(sent)
        ends(w)
        await w.run(30)
        await p.set_setting("stream_notice", False)
        stream(w)
        await w.run(20)
        assert not asked(sent) and (await p.get_state())["stream"]["offer"]
        await p._unload()
    asyncio.run(go())


def test_picking_something_else_or_the_button_ends_it(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        await p.set_game_mode("aaa")
        stream(w)
        await w.run(90)
        assert await p.ease_stream() and await p.set_game_mode("middle")
        await w.run(10)
        assert p.eased is None and p.now.power() == "middle"
        assert await p.ease_stream()
        await w.run(20)
        w.sys.write("/sys/class/platform-profile/platform-profile-0/profile", "performance")      # Legion button + Y
        await w.run(20)
        assert p.eased is None and p.now.power() == "aaa" and p.power.mode() == "performance"
        await p._unload()
    asyncio.run(go())


def test_with_kid_mode(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        await p.set_game_mode("aaa")
        assert await p.kid_setup("1234")
        await p.kid_lock()
        stream(w)
        await w.run(15)
        assert asked(sent) and await p.ease_stream() and not await p.set_game_mode("full")
        await p._unload()
    asyncio.run(go())
