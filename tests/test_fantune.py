"""Fan speeds made for this handheld: a pretend cooler, its result, and everything back however it ends."""

import asyncio
import json
import random

import pytest
from fakes import put
from test_charging import battery
from world import World

import main

from steamy import batterytest, choices, fantune as ft, settings
from steamy.fan import STEP_TEMPS, interp


class NoLoad:
    """Work that takes some seconds to arrive, and at most `most` watts."""
    on, most, share, idle = False, 99, 0, 5

    def start(self):
        self.on = True

    def stop(self):
        self.on, self.share = False, 0

    steer = batterytest.Load.steer

    def watts(self):
        return min(self.most, self.idle + 25 * self.share)


def degrees_per_watt(fan, dust=1.0):
    """About what the published numbers in coolingtest.py say for 80%, and more with a slower fan."""
    return dust * (1.2 + 64 / (fan + 1))


class Cooler:
    def __init__(self, room=23, dust=1.0, jumps=0, most=99, slow=25, idle=5):
        self.t = ft.FanTune(NoLoad())
        self.t.load.most, self.t.load.idle = most, idle
        self.room, self.dust, self.jumps, self.slow = room, dust, jumps, slow
        self.now, self.temp, self.real, self.hottest = 0, room + 15, 30, 0

    def second(self, **more):
        self.now += 1
        self.real += (self.t.fan - self.real) / 4
        watts = self.t.load.watts()
        self.temp += (self.room + degrees_per_watt(self.real, self.dust) * watts - self.temp) / self.slow
        self.hottest = max(self.hottest, self.temp)
        s = {"control_temp": round(self.temp + random.uniform(-self.jumps, self.jumps), 1), "apu_w": watts, "ac_online": False, **more}
        return self.t.look(self.now, s, round(self.real * 75))

    def run(self):
        self.t.begin(self.now, False)
        for _ in range(900):
            news = self.second()
            if news and not self.t.running:
                return news

    def settles_at(self, watts):
        """The temperature with the new speeds in use and this much work, however long it lasts."""
        steps, temp = self.t.result["steps"], 50.0
        for _ in range(3000):
            temp += (self.room + degrees_per_watt(max(1, interp(steps, temp)), self.dust) * watts - temp) / 200
        return temp


@pytest.mark.parametrize("room", [15, 23, 30])
@pytest.mark.parametrize("dust", [0.9, 1.0, 1.25])
@pytest.mark.parametrize("jumps", [0, 3])
@pytest.mark.parametrize("slow", [12, 25, 45])
def test_finds_the_slowest_fan_that_is_enough(room, dust, jumps, slow):
    random.seed(2)
    c = Cooler(room, dust, jumps, slow=slow)
    assert c.run() == "finished" and not c.t.load.on and not c.t.running
    steps, points = c.t.result["steps"], c.t.result["points"]
    assert 180 <= c.now <= 450 and c.hottest < 84
    assert steps == sorted(steps) and steps[-1] == 100 and steps[4] >= 80 and all(v % 5 == 0 for v in steps)
    before = ft.LEAST_FAN
    for p, watts, (_, limit) in zip(points, (5, 9.3, 13.7, 18), ft.PARTS):
        assert p["watts"] == pytest.approx(watts, rel=0.16)
        assert p["temp"] <= limit + 5 or p["fan"] >= 95
        assert p["fan"] <= before + 5 or p["temp"] >= limit - 9     # and not far too fast
        assert p["fan"] >= before                                   # more work never means less fan
        before = p["fan"]
    if not c.t.result["hot"]:
        assert c.settles_at(18) <= 77 and c.settles_at(8) <= 63 and c.settles_at(30) < 90 or dust > 1 or room > 23


def test_little_work_means_little_fan():
    for idle in (4, 7):
        c = Cooler(idle=idle)
        assert c.run() == "finished"
        assert c.t.result["points"][0]["fan"] == ft.LEAST_FAN and c.t.result["steps"][:2] == [ft.LEAST_FAN] * 2


@pytest.mark.parametrize("idle, jumps", [(17, 0), (16, 3), (13, 3)])
def test_busy_with_something_else(idle, jumps):
    """The first real run: 16 to 18 W in every part, and a result that was upside down."""
    random.seed(1)
    c = Cooler(room=26, idle=idle, jumps=jumps)
    assert c.run() == "background" and c.t.result is None and c.now <= ft.MOST_S + 5 and not c.t.load.on


def test_busy_later():
    c = Cooler()
    c.t.begin(0, False)
    while c.t.part != 2:
        c.second()
    c.t.load.idle = 21
    news = None
    while c.t.running:
        news = c.second()
    assert news == "background" and c.t.result is None


@pytest.mark.parametrize("each", [16, 22, 40])
@pytest.mark.parametrize("target", [9, 13.5, 18])
def test_the_load_stays_steady(each, target):
    """With the real steering, a number that jumps by 4 W and is two seconds old, and whatever a full load takes."""
    random.seed(3)
    load, rows, shown, real = batterytest.Load(1), [], [6.0] * 2, []
    for now in range(100):
        rows.append((now, 50, shown[0] + random.uniform(-4, 4), 1500))
        ft.steer(load, rows, False, target)
        real.append(6 + each * load.share)
        shown = [shown[1], real[-1]]
    late = real[40:]
    assert sum(late) / len(late) == pytest.approx(target, rel=0.1) and max(late) - min(late) < 4


def test_a_warm_or_dusty_place_gets_more_air():
    found = []
    for room, dust in ((18, 1.0), (23, 1.0), (30, 1.0), (30, 1.25)):
        c = Cooler(room, dust)
        c.run()
        found.append(sum(c.t.result["steps"]))
    assert found[0] < found[2] < found[3] and found[1] <= found[2]


def test_too_hot():
    c = Cooler(35, 2.1)      # a very bad one: what it learned until then still counts
    assert c.run() == "finished" and c.t.result["hot"] and c.hottest < 89
    assert c.t.result["steps"][4] == 100
    c = Cooler(75)           # hot without any work
    assert c.run() == "hot" and c.t.result is None


def test_ends_at_once_far_too_hot():
    c = Cooler()
    c.t.begin(0, False)
    assert c.second(control_temp=89) == "hot" and not c.t.load.on


def test_not_enough_work():
    assert Cooler(most=9).run() == "load"


@pytest.mark.parametrize("why, more", [("charger", {"ac_online": True}), ("unreadable", {"control_temp": None}), ("unreadable", {"apu_w": None})])
def test_what_ends_it(why, more):
    c = Cooler()
    c.t.begin(0, False)
    for _ in range(80):
        c.second()
    assert c.second(**more) == why and not c.t.load.on and c.t.result is None


@pytest.mark.parametrize("percent, warm", [(40, False), (5, False), (10, True)])
def test_a_fan_that_does_its_own_thing(percent, warm):
    """40% while 20% is asked is close enough for the controller, but useless here."""
    t = ft.FanTune(NoLoad())
    t.begin(0, False)
    news = None
    for now in range(1, 200):
        news = news or t.look(now, {"control_temp": 70 if warm else 48, "apu_w": 5, "ac_online": False}, percent * 75)
    assert news == "fan" and t.result is None


def test_faster_than_asked_is_what_counts():
    t = ft.FanTune(NoLoad())
    t.begin(0, False)
    t.fan = 40
    t._keep(75, [(0, 75, 13, 6000)])
    t._keep(75, [(0, 75, 13, 3100)])
    t._keep(75, [(0, 75, 13, None)])
    assert [p["fan"] for p in t.points] == [80, 40, 40]


def at(temp, fan):
    return {"temp": temp, "fan": fan, "watts": 10}


def test_the_speeds():
    assert ft.speeds([at(44, 20), at(52, 20), at(66, 35), at(72, 55)]) == [20, 20, 30, 50, 80, 100]
    assert ft.speeds([at(50, 60), at(58, 90), at(70, 100)]) == [60, 60, 95, 100, 100, 100]
    assert ft.speeds([at(60, 50), at(60, 40), at(55, 60)]) == [50, 50, 50, 75, 100, 100]
    # One that was cooler with more work and a faster fan does not make the fan faster for little work.
    assert ft.speeds([at(50, 20), at(63, 20), at(62, 40), at(71, 45)])[:3] == [20, 20, 20]
    for _ in range(300):
        steps = ft.speeds([at(random.randint(30, 85), random.randint(20, 100)) for _ in range(random.randint(1, 4))])
        assert steps == sorted(steps) and len(steps) == len(STEP_TEMPS) and all(a >= b for a, b in zip(steps, ft.FLOOR))


def test_only_a_real_result_is_loaded():
    c = Cooler()
    c.run()
    assert ft.clean(json.loads(json.dumps(c.t.result))) == c.t.result
    for bad in (None, 3, [], {}, {"steps": [1] * 6}, {**c.t.result, "points": [1, 2]}, {**c.t.result, "steps": ["x"] * 6},
                {**c.t.result, "steps": [20]}, {**c.t.result, "at": None}, {**c.t.result, "steps": [float("nan")] * 6},
                {k: v for k, v in c.t.result.items() if k != "way"}):         # from 3.7.0
        assert ft.clean(bad) is None
    assert ft.clean({**c.t.result, "steps": [0] * 6})["steps"] == list(ft.FLOOR)
    kept = settings.clean({"tuned": c.t.result, "tuned_on": True})
    assert kept["tuned"] == c.t.result and kept["tuned_on"]
    old = settings.clean({"tuned": {**c.t.result, "way": 1}, "tuned_on": True})
    assert old["tuned"] is None and not old["tuned_on"]


def test_the_choice():
    def fan(tuned, on, **data):
        return choices.Choices({**choices.EMPTY, "fan_enabled": True, "power_owner": "app", "profiles": {"default": {"tdp": 15}}, **data}, tuned=tuned, tuned_on=on).fan()
    assert fan(True, True) == "tuned" and fan(True, False) == "balanced" and fan(False, True) == "balanced"
    assert fan(True, False, sync_fan=False, preset="tuned") == "tuned"
    assert fan(False, False, sync_fan=False, preset="tuned") == "balanced"      # it is gone: something safe


# ------------------------------------------------------------ the whole app
class Heat:
    def __init__(self, tmp_path, monkeypatch, **kw):
        self.sent, self.temp = [], 45.0

        async def emit(*a):
            self.sent.append(a)
        monkeypatch.setattr(main.decky, "emit", emit)
        monkeypatch.setattr(main.batterytest, "Load", NoLoad)
        self.w = World(tmp_path, monkeypatch, **kw)
        battery(self.w, 80, -10)
        self.show(6)

    def show(self, watts):
        put(self.w.root, "/sys/class/hwmon/hwmon0/temp1_input", round(self.temp * 1000))
        put(self.w.root, "/sys/class/hwmon/hwmon1/power1_input", round(watts * 1e6))

    async def run(self, seconds, until_over=False):
        for _ in range(seconds):
            watts = self.p.tune.load.watts()
            self.temp += (23 + degrees_per_watt((self.p.rpm or 1500) / 75) * watts - self.temp) / 25
            self.show(watts)
            await self.w.run(1)
            if until_over and not self.p.tune.running:
                break
        await self.w.run(3)

    async def begin(self):
        self.p = p = await self.w.start()
        await self.w.run(3)
        await p.set_game_mode("indie")
        await self.w.run(30)
        self.before = p.power.mode(), p.now.data, p.settings["sets"]
        assert await p.start_fan_tune() == "started"
        for start in (p.start_fan_tune, p.start_cooling_test, p.prepare_battery_test):
            assert await start() == "busy"
        assert await p.download_update() == {"error": "testing"}
        return p

    def all_back(self):
        return (self.p.power.mode(), self.p.now.data, self.p.settings["sets"]) == self.before and not self.p.tune.load.on


def test_in_the_app(tmp_path, monkeypatch):
    async def go():
        h = Heat(tmp_path, monkeypatch)
        p = await h.begin()
        await h.run(30)
        view = (await p.get_state())["fan_tune"]
        assert view["part"] == "rest" and view["result"] is None and not view["used"] and p.tune.load.on
        assert (await p.battery_test_timers())["awake"] and p.fan.requested == p.tune.fan
        assert not await p.use_tuned(True)
        await h.run(700, True)
        view = (await p.get_state())["fan_tune"]
        assert view["last"] == "finished" and view["part"] is None and len(view["result"]["points"]) == 4 and h.all_back()
        assert [a[1] for a in h.sent if a[0] == "fan_tune"] == ["started", "light", "medium", "heavy", "finished"]
        assert not view["used"] and p.now.fan() == "quiet"
        steps = view["result"]["steps"]
        # Together: for every choice, but never in a test.
        assert await p.use_tuned(True)
        for choice in ("indie", "aaa"):
            await p.set_game_mode(choice)
            await h.w.run(2)
            assert (await p.get_state())["fan_tune"]["used"] and p.fan.requested == interp(steps, round(h.temp, 1))
        assert (await p.get_state())["fan"]["presets"]["tuned"] == steps
        p.bt.state = "running"
        assert p.now.fan() == "balanced"
        p.bt.state = None
        assert await p.use_tuned(False) and p.now.fan() == "loud"
        # Separately: one of the fan choices.
        await p.set_control("separate")
        assert await p.use_tuned(True) and p.now["preset"] == "tuned" and (await p.get_state())["fan_tune"]["used"]
        assert await p.use_tuned(False) and p.now["preset"] == "balanced"
        await p.set_control("off")
        assert await p.use_tuned(True) and p.now.parts() == {"fan"} and p.now.fan() == "tuned"
        assert json.dumps((await p.get_state()))
        await p._unload()
        again = await h.w.start()
        assert again.settings["tuned"]["steps"] == steps and again.now.fan() == "tuned"
        await again._unload()
    asyncio.run(go())


@pytest.mark.parametrize("how", ["charger", "game", "cancelled", "changed", "slept", "fan", "interrupted"])
def test_everything_goes_back(tmp_path, monkeypatch, how):
    async def go():
        h = Heat(tmp_path, monkeypatch)
        p = await h.begin()
        await h.run(150)
        assert p.tune.running
        if how == "charger":
            battery(h.w, 80, 20, plugged=True)
        elif how == "game":
            await p.set_running_game(570, "Dota")
        elif how == "cancelled":
            await p.stop_fan_tune()
        elif how == "changed":
            await p.set_game_mode("middle")
        elif how == "slept":
            h.w.asleep += 600
        elif how == "fan":
            h.w.ec.ignores = 40
        else:
            await p._unload()
            assert not p.tune.load.on and h.w.ec.switch() == 0 and p.tune.last == how
            return
        await h.w.run(200 if how == "fan" else 6)
        assert p.tune.last == how and p.settings["tuned"] is None and not p.tune.load.on
        assert p.now.data["power"] == ("middle" if how == "changed" else "indie")
        assert how in ("changed", "fan") or p.power.mode() == h.before[0]
        await p._unload()
    asyncio.run(go())


def test_not_with_kid_mode_and_not_when_warm(tmp_path, monkeypatch):
    async def go():
        h = Heat(tmp_path, monkeypatch)
        h.p = p = await h.w.start()
        h.temp = 70
        h.show(6)
        await h.w.run(3)
        assert (await p.get_state())["fan_tune"]["ready"] == {"battery": True, "game": True, "quiet": True, "cool": False}
        assert await p.start_fan_tune() == "not_ready" and not await p.use_tuned(True)
        h.temp = 45
        h.show(17)
        await h.w.run(20)
        view = (await p.get_state())["fan_tune"]
        assert not view["ready"]["quiet"] and view["ready"]["cool"] and view["idle_w"] == 17 and await p.start_fan_tune() == "not_ready"
        h.show(6)
        await h.w.run(20)
        assert all((await p.get_state())["fan_tune"]["ready"].values())
        monkeypatch.setattr(p.kid, "locked", lambda: True)
        assert await p.start_fan_tune() is False
        await p._unload()
    asyncio.run(go())


def test_only_where_the_fan_is_known(tmp_path, monkeypatch):
    async def go():
        w = World(tmp_path, monkeypatch, code="83N0")
        p = await w.start()
        await w.run(3)
        assert (await p.get_state())["fan_tune"] is None and await p.start_fan_tune() == "unavailable"
        await p._unload()
    asyncio.run(go())
