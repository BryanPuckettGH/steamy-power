"""The warning in the middle of the screen: when it comes, what stands still, and that all of it ends."""

import asyncio
import os

import pytest
from fakes import put
from world import MODE

import main
from steamy import counter, lowbattery

BAT = "/sys/class/power_supply/BATT"


@pytest.fixture
def sent(monkeypatch):
    out = []

    async def emit(*a):
        out.append(a)
    monkeypatch.setattr(main.decky, "emit", emit)
    return out


def battery(w, percent, plugged=False):
    put(w.root, f"{BAT}/type", "Battery")
    put(w.root, f"{BAT}/capacity", percent)
    put(w.root, f"{BAT}/status", "Charging" if plugged else "Discharging")
    put(w.root, "/sys/class/power_supply/ACAD/online", int(plugged))


def asked(sent):
    return [a[1:] for a in sent if a[0] == "battery_empty"]


def states(w):
    return "".join(w.sys.read(f"/proc/{pid}/stat").rpartition(") ")[2][0] for pid in (10, 50, 100, 101, 102, 103))


def beacon(w):
    return os.path.exists(str(w.root) + lowbattery.BEACON)


async def beats(w, p, number, seconds):
    for _ in range(seconds):
        said = await p.warning_beat(number)
        await w.run(1)
    return said


def test_from_the_warning_to_the_button(world, sent):
    async def go():
        w = world()
        battery(w, 6)
        p = await w.start()
        w.game()
        await p.set_running_game(570, "A game")
        await w.run(20)
        assert not asked(sent) and w.signals == []
        battery(w, 5)
        await w.run(4)
        assert asked(sent) == [(5, 1)]
        assert states(w) == "SSSSSS" and not beacon(w)           # nothing before somebody can see why
        said = await beats(w, p, 1, 20)
        assert said == {"percent": 5, "plugged": False, "weak": False, "paused": True}
        assert states(w) == "SSSTTT" and beacon(w) and p.power.mode() == "performance"
        assert await p.warning_read(1)
        assert states(w) == "SSSSSS" and not beacon(w) and p.power.mode() == "balanced"
        assert await p.warning_beat(1) is None                   # one that was still on its way
        battery(w, 3)
        await w.run(60)
        assert len(asked(sent)) == 1 and states(w) == "SSSSSS"   # once is enough
        await p.on_resume()
        await w.run(6)
        assert len(asked(sent)) == 2                             # but not for whoever wakes it
        await p._unload()
    asyncio.run(go())


def test_own_choices_come_back(world):
    async def go():
        w = world()
        battery(w, 50)
        p = await w.start()
        w.game()
        await p.set_game_mode("own")
        await p.set_fan_preset("quiet")
        await p.set_profile_value("tdp", 12)
        await w.run(10)
        assert p.fan.driving and p.power.mode() == "custom"
        await p.try_warning()
        await beats(w, p, 1, 90)
        assert p.power.mode() == "performance" and w.ec.switch() == 0 and p.fan.gave_up is None
        assert (await p.get_state())["game_mode"] == "own"       # it was not taken for the Legion button
        await p.warning_read(1)
        await w.run(20)
        assert p.power.mode() == "custom" and set(p.power.rails().values()) == {12} and p.fan.driving
        assert not p.settings["fan_needs_custom"] and p.power_status == "ok"
        await p._unload()
    asyncio.run(go())


def test_the_window_disappears(world, sent):
    async def go():
        w = world()
        battery(w, 4)
        p = await w.start()
        w.game()
        await w.run(5)
        await beats(w, p, 1, 3)
        assert "T" in states(w)
        await w.run(lowbattery.LOST_S + 1)
        assert states(w) == "SSSSSS" and not beacon(w) and p.power.mode() == "balanced"
        await w.run(lowbattery.AGAIN_S)
        assert len(asked(sent)) == 2                             # nobody has read it
        await p._unload()
    asyncio.run(go())


def test_a_page_that_is_late(world, sent):
    async def go():
        w = world()
        battery(w, 4)
        p = await w.start()
        await w.run(26)
        assert [n for _, n in asked(sent)] == [1, 2, 3]
        assert await p.warning_beat(2) is None and await p.warning_beat(3)
        await p._unload()
    asyncio.run(go())


@pytest.mark.parametrize("how", ["unload", "crash"])
def test_no_game_stays_frozen(world, how):
    async def go():
        w = world()
        battery(w, 4)
        p = await w.start()
        w.game()
        await w.run(5)
        await beats(w, p, 1, 2)
        assert "T" in states(w)
        if how == "unload":
            await p._unload()
        else:
            for t in p.tasks:
                t.cancel()
            w.process(103, 1, "another", state="T", born=7)      # its number was given to something else
            await w.start()
            assert states(w)[-1] == "T"
            put(w.root, "/proc/103/stat", "103 (x) S 1 " + "0 " * 20)
        assert states(w) == "SSSSSS" and w.sys.read(MODE) == "balanced" and not beacon(w)
        await w.plugin._unload()
    asyncio.run(go())


def test_plugged_in_while_it_is_open(world, sent):
    async def go():
        w = world()
        battery(w, 4)
        p = await w.start()
        w.game()
        await w.run(5)
        await beats(w, p, 1, 2)
        battery(w, 4, plugged=True)
        said = await beats(w, p, 1, 3)
        assert said["plugged"] and "T" in states(w) and not beacon(w)      # it goes on when somebody says so
        await p.warning_read(1)
        await w.run(5)
        battery(w, 4)
        await w.run(5)
        assert len(asked(sent)) == 2                                       # unplugged again: a new warning
        await p._unload()
    asyncio.run(go())


def test_switched_off_or_without_the_pause(world, sent):
    async def go():
        w = world()
        battery(w, 4)
        p = await w.start()
        w.game()
        await p.set_running_game(570, "A game")
        await p.set_setting("battery_warning", False)
        await w.run(20)
        assert not asked(sent)
        await p.set_setting("battery_warning", True)
        await p.set_setting("battery_warning_pause", False)
        await w.run(5)
        said = await beats(w, p, 1, 2)
        assert not said["paused"] and w.signals == [] and beacon(w)
        assert p.power.mode() == "balanced"           # red would take more watts while the game goes on
        await p._unload()
    asyncio.run(go())


def test_on_the_desktop_and_with_kid_mode(world):
    async def go():
        w = world()
        battery(w, 4)
        p = await w.start()
        w.game()
        w.process(10, 1, "kwin_wayland")
        await p.kid_setup("1234")
        await p.kid_lock()
        await w.run(5)
        assert not (await p.warning_beat(1))["paused"] and w.signals == []
        assert await p.warning_read(1)                # without the PIN
        assert not await p.try_warning() and not await p.set_setting("battery_warning", False)
        await p._unload()
    asyncio.run(go())


def test_trying_it_out(world, sent):
    async def go():
        w = world()
        battery(w, 80, plugged=True)
        p = await w.start()
        await w.run(5)
        assert await p.try_warning() and asked(sent) == [(80, 1)]
        await beats(w, p, 1, 12)
        assert beacon(w) and p.low.state == "open"
        await p.warning_read(1)
        await w.run(20)
        assert len(asked(sent)) == 1 and not beacon(w)
        await p._unload()
    asyncio.run(go())


def test_another_handheld_keeps_its_mode(world):
    async def go():
        w = world(code="83N0")
        p = await w.start()
        await w.run(3)
        before = p.power.mode()
        await p.try_warning()
        await beats(w, p, 1, 3)
        assert p.power.mode() == before
        await p.warning_read(1)
        await p._unload()
    asyncio.run(go())


def test_a_charger_that_is_slowly_too_weak(world, sent):
    async def go():
        w = world(code="Galileo")
        for name, value in (("current_now", 1_500_000), ("voltage_now", 8_000_000), ("charge_now", 3_000_000), ("capacity", 50)):
            w.kernel.put(f"{w.kernel.bat}/{name}", value)
        w.kernel.plug(True)
        w.kernel.put(f"{w.kernel.bat}/status", "Discharging")
        p = await w.start()
        await w.run(100)
        w.kernel.put(f"{w.kernel.bat}/capacity", 49)
        await w.run(60)
        assert not p.weak_charger
        await w.run(60)
        assert p.weak_charger and [a for a in sent if a[0] == "weak_charger"] == [("weak_charger", 49)]
        await p._unload()
    asyncio.run(go())


def test_counted_once(world, monkeypatch):
    async def go():
        w = world()
        monkeypatch.setattr(main.counter, "count", lambda model, version=None: False)       # no internet
        p = await w.start()
        await w.run(main.COUNT_FIRST_S + 5)
        assert not p.settings["counted"]
        monkeypatch.setattr(main.counter, "count", lambda model, version=None: w.counted.append((model, version) if version else model) or True)
        await w.run(main.COUNT_AGAIN_S)
        await p._unload()
        p = await w.start()
        await w.run(main.COUNT_FIRST_S + 5)
        assert w.counted == ["go1", ("go1", "test")] and p.settings["counted"]
        await p._unload()
        monkeypatch.setattr(main.decky, "DECKY_PLUGIN_VERSION", "3.8.0")       # after an update only the version
        p = await w.start()
        await w.run(main.COUNT_FIRST_S + 5)
        assert w.counted[2:] == [("go1", "3.8.0")] and p.settings["counted_version"] == "3.8.0"
        await p._unload()
    asyncio.run(go())


def test_what_is_sent():
    import io
    seen = []

    def fetch(request, **kw):
        seen.append(request)
        return io.BytesIO(b"counted: go1\n")
    assert counter.count("go1", fetch=fetch) and counter.count(None, fetch=fetch) and counter.count("somebody's own name", fetch=fetch)
    assert counter.count("go1", "3.7.0", fetch) and not counter.count("go1", "?", fetch)
    ends = [r.full_url.rsplit("/", 1)[1] for r in seen]
    assert ends == ["go1.txt", "other.txt", "other.txt", "go1-3.7.0.txt"]
    assert seen[3].full_url.split("/")[-2] == "version-count-3.7"
    assert all(r.data is None and dict(r.header_items()) == {"User-agent": "Steamy Power"} for r in seen)

    def offline(request, **kw):
        raise OSError
    assert not counter.count("go1", fetch=offline)
