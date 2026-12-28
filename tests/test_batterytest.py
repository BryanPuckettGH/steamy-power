"""The battery test: what it measures, and that everything goes back however it ends."""

import asyncio
import json
import os

import pytest
from fakes import put
from test_charging import BAT, battery
from world import World

import main
from steamy import batterytest

LIGHT = "/sys/class/backlight/amdgpu_bl0"
BOOT = "/proc/sys/kernel/random/boot_id"


class NoLoad:
    """Real work for the processor has no place in a test."""
    share, on = 0.0, False

    def start(self):
        self.on = True

    def stop(self):
        self.on = False

    def steer(self, watts, hot):
        pass


@pytest.fixture
def sent(monkeypatch):
    out = []

    async def emit(*a):
        out.append(a)
    monkeypatch.setattr(main.decky, "emit", emit)
    return out


@pytest.fixture
def w(tmp_path, monkeypatch, sent):
    monkeypatch.setattr(batterytest, "Load", NoLoad)
    w = World(tmp_path, monkeypatch)
    battery(w, 80, 20, plugged=True)
    for k, v in (("energy_full", 44_300_000), ("energy_full_design", 49_200_000), ("voltage_min_design", 7_720_000), ("voltage_now", 8_400_000)):
        put(w.root, f"{BAT}/{k}", v)
    put(w.root, f"{LIGHT}/brightness", 200)
    put(w.root, f"{LIGHT}/max_brightness", 255)
    put(w.root, BOOT, "one")
    return w


def news(sent):
    return [a[1] for a in sent if a[0] == "battery_test"]


def light(w):
    return w.sys.int(f"{LIGHT}/brightness")


async def begin(w):
    """Until it runs, from 100%."""
    p = await w.start()
    await w.run(3)
    assert await p.prepare_battery_test() == "started"
    battery(w, 100, 0, plugged=True, status="Full")
    await w.run(3)
    assert await p.start_battery_test() == "started"
    battery(w, 100, -18)
    await w.run(4)
    assert p.bt.running and p.bt.load.on
    return p


async def drain(w, down_to, start=100, step=20, watts=18):
    """`step` seconds for each percent."""
    for percent in range(start - 1, down_to - 1, -1):
        battery(w, percent, -watts)
        await w.run(step)


def test_from_full_to_the_result(w, sent):
    async def go():
        p = await w.start()
        await w.run(3)
        await p.set_game_mode("aaa")
        await w.run(3)
        mode = p.power.mode()
        assert (await p.get_state())["battery_test"] == {"state": None, "full": False, "unseen": False, "last": None, "older": [], "run": None, "blocked": None, "off_s": None}
        assert await p.prepare_battery_test() == "started"
        assert await p.prepare_battery_test() == "busy"
        await w.run(3)
        assert await p.start_battery_test() == "notFull"
        assert p.bt.state == "waiting" and light(w) == 200 and p.power.mode() == mode
        battery(w, 100, 0, plugged=True, status="Full")
        await w.run(3)
        assert p.bt.state == "waiting" and (await p.get_state())["battery_test"]["full"] and news(sent) == ["full"]
        battery(w, 98, -18)                             # out before Start was pressed: back to the checklist
        await w.run(3)
        assert p.bt.state == "waiting" and await p.start_battery_test() == "notFull"
        battery(w, 100, 0, plugged=True, status="Full")
        await w.run(3)
        await p.set_running_game(570, "Dota")
        assert await p.start_battery_test() == "game"
        await p.set_running_game(None, None)
        assert await p.start_battery_test() == "started" and p.bt.state == "ready"
        await w.run(3)
        assert p.bt.state == "ready" and news(sent) == ["full"]
        battery(w, 100, -18)
        await w.run(5)
        assert p.bt.running and news(sent) == ["full", "running"]
        assert light(w) == 102 and p.now.data["power"] == "middle"
        made = (await p.get_state())["battery_test"]["run"]
        assert made["set"]["screen"] and not made["set"]["load"] and (made["aim_w"], made["bright"]) == (18, 40)
        put(w.root, f"{LIGHT}/brightness", 255)         # somebody turns it up
        await w.run(2)
        assert light(w) == 102
        await drain(w, 50)
        view = (await p.get_state())["battery_test"]
        assert view["run"]["set"] == {"screen": True, "load": True, "fan": True, "power": True}
        assert view["blocked"] == "busy" and view["run"]["end"] == 50 and view["run"]["left_s"] == pytest.approx(900, rel=0.05)
        w.asleep += 3600                                # and 10% went with it
        await drain(w, 6, 40)
        assert not [a for a in sent if a[0] == "battery_empty"]
        put(w.root, f"{BAT}/voltage_now", 6_900_000)
        battery(w, 5, -18)
        await w.run(5)
        assert not p.bt.running and not p.bt.load.on and news(sent)[-1] == "finished"
        assert light(w) == 200 and p.now.data["power"] == "aaa" and p.power.mode() == mode
        r = p.bt.results[-1]
        # 18 W for about 1680 s are 8.4 Wh, for 84 percent. The other 11 went while it slept
        assert (r["reason"], r["start"], r["end"], r["used"], r["watts"], r["steady"]) == ("finished", 100, 5, 84, 18.0, True)
        assert 3600 <= r["slept_s"] <= 3602
        assert r["whole"] == pytest.approx(10, abs=0.2) and r["new_wh"] == 49.2 and r["lost"] == pytest.approx(39.2, abs=0.2)
        assert r["percent"] == round(r["whole"] / 49.2 * 100)
        assert r["mah"]["new"] == 6373 and r["mah"]["whole"] == pytest.approx(r["whole"] / 7.72 * 1000, abs=8)
        assert r["mah"]["lost"] == pytest.approx(6373 - r["mah"]["whole"], abs=2)
        assert r["new_lasts_s"] == pytest.approx(49.2 * 0.84 / 18 * 3600, abs=30) and r["volts"] == [8.4, 6.9]
        view = (await p.get_state())["battery_test"]
        assert view["unseen"] and 110 <= view["off_s"] <= 120
        await w.run(20)
        assert not [a for a in sent if a[0] == "battery_empty"]      # one window is enough
        await p.keep_on()
        await w.run(130)
        assert [a for a in sent if a[0] == "battery_empty"] and not w.switched_off
        await p.battery_test_seen()
        assert not (await p.get_state())["battery_test"]["unseen"]
        assert not os.path.exists(p.bt.path) and len(json.load(open(p.bt.results_path))) == 1
        await p._unload()
    asyncio.run(go())


@pytest.mark.parametrize("how", ["plugged", "game", "cancelled", "changed", "interrupted", "unreadable"])
def test_everything_goes_back(w, sent, how):
    async def go():
        p = await begin(w)
        await drain(w, 90, step=10)
        assert light(w) == 102
        if how == "plugged":
            battery(w, 90, 20, plugged=True)
        elif how == "game":
            await p.set_running_game(570, "Dota")
        elif how == "cancelled":
            await p.stop_battery_test()
        elif how == "changed":
            await p.set_game_mode("indie")
        elif how == "interrupted":
            await p._unload()
        else:
            os.remove(w.root / f"{BAT[1:]}/power_now")
            await w.run(70)
        if how != "interrupted":
            await w.run(4)
        assert p.bt.state is None and not p.bt.load.on and light(w) == 200
        r = p.bt.results[-1]
        assert r["reason"] == how and r["whole"] is None and r["percent"] is None and r["mah"] == {"whole": None, "new": 6373, "lost": None}
        if how == "changed":
            assert p.now.data["power"] == "indie"
        if how != "interrupted":
            assert news(sent)[-1] == how
            await p._unload()
    asyncio.run(go())


@pytest.mark.parametrize("boot, reason", [("one", "interrupted"), ("two", "died")])
def test_the_power_is_gone(w, sent, boot, reason):
    """What was measured is there after the next start. A few seconds may be missing."""
    async def go():
        p = await begin(w)
        await p.battery_test_timers({"system_idle_suspend_battery_sec": 900}, True)
        await p.battery_test_timers({"system_idle_suspend_battery_sec": 5, "idle_backlight_dim_battery_seconds": 300}, True)
        await drain(w, 30)
        for t in p.tasks:
            t.cancel()
        w.waiting.clear()
        assert light(w) == 102
        put(w.root, BOOT, boot)
        battery(w, 60, 20, plugged=True)
        p = await w.start()
        await w.run(3)
        r = p.bt.results[-1]
        assert (r["reason"], r["end"]) == (reason, 30) and r["whole"] == pytest.approx(10, abs=0.5)
        assert light(w) == 200 and p.bt.state is None
        assert await p.battery_test_timers() == {"awake": False, "timers": {"system_idle_suspend_battery_sec": 900, "idle_backlight_dim_battery_seconds": 300}}
        await p.battery_test_timers(None, True)
        assert await p.battery_test_timers() == {"awake": False, "timers": None} and not os.path.exists(p.bt.path)
        await p._unload()
    asyncio.run(go())


def test_the_charge_limit_waits(w, sent):
    async def go():
        p = await w.start()
        await w.run(3)
        await p.set_setting("charge_limit", True)
        limited = p.power.charge_limited()
        await p.prepare_battery_test()
        lifted = p.power.charge_limited()
        assert (limited, lifted) == (True, False)
        await p.stop_battery_test()
        await w.run(4)
        assert p.power.charge_limited() and p.settings["charge_limit"]
        await p._unload()
    asyncio.run(go())


def test_what_stops_it_from_starting(w, sent):
    async def go():
        p = await w.start()
        await w.run(3)
        assert await p.start_battery_test() == "notFull"       # without the checklist
        os.remove(w.root / f"{BAT[1:]}/power_now")
        await w.run(3)
        assert await p.prepare_battery_test() == "unreadable"
        await p._unload()
    asyncio.run(go())


def alone(tmp_path):
    t = batterytest.BatteryTest(main.hw.Sys(str(tmp_path), log=print), str(tmp_path / "data"), load=NoLoad())
    put(tmp_path, BOOT, "one")
    t.begin(0)
    look = lambda now, percent, plugged=False, watts=-18, **more: t.look(now, {"battery_pct": percent, "ac_online": plugged, "battery_w": watts, **more}, fresh=(49.2, 7.72))
    return t, look


def test_sleep_and_a_sudden_drop(tmp_path):
    t, look = alone(tmp_path)
    assert look(1, 100, True, 0) == "full" and t.start() and look(2, 100) == "running"
    now = 2
    for percent in range(99, 59, -1):
        for _ in range(30):
            now += 1
            look(now, percent)
    now += 3600      # asleep, and 5% went with it
    look(now, 55)
    for percent in range(54, 40, -1):
        for _ in range(30):
            now += 1
            look(now, percent)
    look(now + 1, 20)
    r = t.end("cancelled") and t.results[-1]
    assert r["slept_s"] == 3600 and r["seconds"] == pytest.approx(54 * 30, abs=5)
    assert r["used"] == 75 and r["fell"][1] == 20 and r["fell"][0] - 20 >= 20


def test_nearly_full_is_enough(tmp_path):
    t, look = alone(tmp_path)
    assert look(1, 96, True, 0.2) is None and look(100, 96, True, 0.2) is None
    assert look(122, 96, True, 0.2) == "full" and look(200, 95, True, -3) is None and t.full
    assert look(201, 94, True, -3) is None and not t.full and not t.start()
    t, look = alone(tmp_path)
    assert look(1, 60) is None and look(5, 60) is None and not t.start()          # the plug is out: it waits
    assert look(batterytest.WAIT_S + 1, 60) == "waited" and t.state is None and not t.results


def test_nothing_to_save_to(tmp_path):
    t, look = alone(tmp_path)
    look(1, 100, True, 0)
    t.start()
    (tmp_path / "data").write_text("a file, not a folder")
    assert look(2, 100) == "disk" and t.state is None and not t.load.on


def test_the_load_finds_its_watts():
    """A handheld that takes 8 W by itself and up to 22 W more, with a number that is three seconds old."""
    load, shown = batterytest.Load(1), [8.0] * 3
    for _ in range(400):
        load.steer(shown[0], False)
        shown = shown[1:] + [8 + 22 * load.share]
    assert shown[-1] == pytest.approx(batterytest.TARGET_W, abs=0.3)
    for _ in range(40):
        load.steer(shown[-1], True)
    assert load.share == 0


def test_the_load_works_and_stops():
    import threading
    import time
    before, load = threading.active_count(), batterytest.Load(2)
    load.start()
    load.share = 0.2
    used = time.process_time()
    time.sleep(1)
    assert time.process_time() - used > 0.15 and threading.active_count() == before + 2
    load.stop()
    time.sleep(0.4)
    assert threading.active_count() == before


def test_a_screen_that_cannot_be_set(tmp_path):
    put(tmp_path, f"{LIGHT}/brightness", 200)
    put(tmp_path, f"{LIGHT}/max_brightness", 255)
    tried, s = [], main.hw.Sys(str(tmp_path), log=print)
    s.write = lambda path, value: tried.append(value)       # and None: it did not work
    screen = batterytest.Screen(s)
    plan = screen.plan()
    assert screen.holds(plan) is False
    for _ in range(20):
        screen.hold(plan)
    assert len(tried) == 5 and screen.holds(plan) is None


async def finish(w):
    p = await begin(w)
    await drain(w, 40, step=5)
    battery(w, 5, -18)
    await w.run(5)
    assert news_of(p) == "finished" and p._off_at
    return p


def news_of(p):
    return p.bt.results[-1]["reason"]


def test_nobody_is_there(w, sent):
    """It is saved first, switches off, and the result waits for the next start."""
    async def go():
        p = await finish(w)
        await w.run(100)
        assert not w.switched_off and json.load(open(p.bt.results_path))[-1]["seen"] is False
        await w.run(30)
        assert len(w.switched_off) == 1 and p._off_at is None
        await w.run(200)
        assert len(w.switched_off) == 1
        await p._unload()
        p = await w.start()
        assert (await p.get_state())["battery_test"]["unseen"]
        await p.battery_test_seen()
        await p._unload()
        p = await w.start()
        view = (await p.get_state())["battery_test"]
        assert not view["unseen"] and view["last"]["reason"] == "finished"
        await p._unload()
    asyncio.run(go())


@pytest.mark.parametrize("how", ["charger", "game", "sleep", "again"])
def test_somebody_is_there(w, sent, how):
    async def go():
        p = await finish(w)
        if how == "charger":
            battery(w, 5, 20, plugged=True)
        elif how == "game":
            await p.set_running_game(570, "Dota")
        elif how == "sleep":
            await p.on_resume()
        else:
            assert await p.prepare_battery_test() == "started"
        await w.run(130)
        assert not w.switched_off and p._off_at is None
        await p._unload()
    asyncio.run(go())


def test_only_the_end_of_the_test_switches_off(w, sent):
    async def go():
        p = await begin(w)
        await drain(w, 20, step=5)
        await p.stop_battery_test()
        await w.run(130)
        assert not w.switched_off and p._off_at is None
        await p._unload()
    asyncio.run(go())


def test_ended_while_it_is_being_saved(tmp_path):
    """Saving happens in a thread. It must not bring the ended test back."""
    import threading
    t, look = alone(tmp_path)
    look(1, 100, True, 0)
    t.start()
    look(2, 100)
    for now in range(3, 100):
        look(now, 99)
    savers = [threading.Thread(target=t.save) for _ in range(20)]
    for s in savers:
        s.start()
    t.end("cancelled")
    for s in savers:
        s.join()
    assert not os.path.exists(t.path)


def test_half_a_file_is_never_read(tmp_path):
    """The power goes while it writes: the last whole one counts."""
    t, look = alone(tmp_path)
    look(1, 100, True, 0)
    t.start()
    look(2, 100)
    for now in range(3, 200):
        look(now, 98)
    t.save()
    with open(t.path + ".tmp", "w") as f:
        f.write('{"run": {"at"')
    put(tmp_path, BOOT, "two")
    again = batterytest.BatteryTest(t.s, str(tmp_path / "data"), load=NoLoad())
    assert again.results[-1]["reason"] == "died" and again.results[-1]["seconds"] == 197 and again.unseen


def test_off_or_else_asleep(monkeypatch):
    import types

    from steamy import system
    asked, works = [], {"poweroff": 1, "suspend": 0}
    monkeypatch.setattr(system.subprocess, "run", lambda words, **k: asked.append(words[-1]) or types.SimpleNamespace(returncode=works[words[-1]]))
    assert system.switch_off() == "suspend" and asked == ["poweroff", "suspend"]
    works["poweroff"] = 0
    assert system.switch_off() == "poweroff"
