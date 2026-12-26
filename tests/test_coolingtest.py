"""The cooling test: a pretend cooler whose worth is known, and everything back however it ends."""

import asyncio
import random

import pytest
from fakes import put
from test_charging import battery
from world import World

import main

from steamy import coolingtest as ct


class NoLoad:
    on, target = False, 0

    def start(self):
        self.on = True

    def stop(self):
        self.on, self.target = False, 0

    def steer(self, watts, hot, target=0):
        self.target = target


class Cooler:
    """`per_watt` degrees for each watt above the room, slowly, as metal does."""

    def __init__(self, folder, per_watt, room=23, most=99, rpm=lambda watts: 6000, jumps=0):
        self.test = ct.CoolingTest(str(folder), NoLoad(), print)
        self.per_watt, self.room, self.most, self.rpm = per_watt, room, most, rpm
        self.now, self.temp, self.hottest, self.jumps = 0, room + 15, 0, jumps

    def second(self, **more):
        self.now += 1
        watts = min(self.most, self.test.load.target or 5)
        self.temp += (self.room + self.per_watt * watts - self.temp) / 25
        self.hottest = max(self.hottest, self.temp)
        s = {"control_temp": round(self.temp + random.uniform(-self.jumps, self.jumps), 1), "apu_w": watts, "ac_online": False, "battery_pct": 80, **more}
        return self.test.look(self.now, s, self.rpm(watts))

    def run(self):
        self.test.begin(self.now)
        for _ in range(900):
            news = self.second()
            if news and news != "high":
                return news

    def result(self):
        return self.test.view(self.now)["result"]


@pytest.mark.parametrize("room", [15, 23, 32])
@pytest.mark.parametrize("per_watt, grade", [(2.0, "good"), (2.5, "unsure"), (3.1, "bad")])
def test_the_room_does_not_matter(tmp_path, room, per_watt, grade):
    c = Cooler(tmp_path, per_watt, room)
    assert c.run() in ("finished", "hot") and not c.test.load.on and not c.test.running
    r = c.result()
    assert r["grade"] == grade and c.hottest < ct.STOP_C + 2
    if r["reason"] == "finished":
        assert r["per_watt"] == pytest.approx(per_watt, abs=0.08) and abs(r["rest"] - room) <= 2 and c.now < 500


@pytest.mark.parametrize("per_watt, room, grade", [(2.0, 23, "good"), (2.0, 32, "good"), (3.1, 23, "bad")])
def test_a_jumpy_sensor(tmp_path, per_watt, room, grade):
    """Single readings up to 6 degrees off do not end it, and do not change the answer."""
    random.seed(1)
    for i in range(20):
        c = Cooler(tmp_path / str(i), per_watt, room, jumps=6)
        assert c.run() in ("finished", "hot") and c.result()["grade"] == grade


def test_too_hot_stops_at_once(tmp_path):
    c = Cooler(tmp_path, 5)
    assert c.run() == "hot" and c.hottest < ct.STOP_C + 6 and c.result()["grade"] == "bad"
    c = Cooler(tmp_path / "2", 2, room=70)      # hot from the start: that says nothing about dust
    assert c.run() == "hot" and c.result() is None and c.test.last == {"reason": "hot", "result": False}


@pytest.mark.parametrize("why, more", [("plugged", {"ac_online": True}), ("unreadable", {"control_temp": None}), ("unreadable", {"apu_w": None})])
def test_what_ends_it(tmp_path, why, more):
    c = Cooler(tmp_path, 2)
    c.test.begin(0)
    for _ in range(50):
        c.second()
    assert c.second(**more) == why and not c.test.load.on and not c.test.results


def test_sleep_and_a_game_and_the_fan(tmp_path):
    fine = {"control_temp": 40, "apu_w": 8}
    for why, now, more in (("slept", 60, {}), ("game", 1, {"game": True}), ("fan", 1, {"fan_lost": True})):
        t = ct.CoolingTest(str(tmp_path), NoLoad())
        t.begin(0)
        assert t.look(now, fine, 6000, **more) == why and not t.load.on


def test_no_number_that_means_nothing(tmp_path):
    assert Cooler(tmp_path, 2, most=12).run() == "load"
    assert Cooler(tmp_path, 2, rpm=lambda w: 6000 if w < 10 else 7400).run() == "fan"
    assert not Cooler(tmp_path, 2).test.results


def test_compared_with_the_own_clean_one(tmp_path):
    c = Cooler(tmp_path, 1.8)
    c.run()
    assert c.test.cleaned(True) and c.result()["change"] is None
    c = Cooler(tmp_path, 1.85)                   # read from the disk again
    c.run()
    r = c.result()
    assert (r["grade"], r["than"], r["differs"]) == ("good", "clean", False)
    c.per_watt = 2.25                            # fine for anybody else, but not for this one
    c.run()
    r = c.result()
    assert (r["grade"], r["than"], r["differs"]) == ("worse", "clean", True) and 20 <= r["change"] <= 30
    assert [o["cleaned"] for o in c.test.view(0)["older"]] == [False, True]


def test_cleaning_that_did_not_help(tmp_path):
    c = Cooler(tmp_path, 2.8)
    c.run()
    assert c.result()["grade"] == "bad" and not c.result()["paste"]
    c.run()
    c.test.cleaned(True)
    r = c.result()
    assert r["paste"] and r["than"] == "before" and not r["differs"]


def test_a_broken_file(tmp_path):
    (tmp_path / "cooling-tests.json").write_text('{"a": 1}')
    assert ct.CoolingTest(str(tmp_path), NoLoad()).results == []


def test_the_checklist():
    fine = {"ac_online": False, "battery_pct": 50, "control_temp": 45}
    assert all(ct.ready(fine, False).values())
    assert [k for k, ok in ct.ready({}, True).items() if not ok] == ["battery", "game", "cool"]


# ------------------------------------------------------------ the whole app
class Heat:
    """The app on a pretend Legion Go that really gets warm."""

    def __init__(self, tmp_path, monkeypatch, per_watt=2.0):
        self.sent, self.per_watt, self.temp = [], per_watt, 45.0

        async def emit(*a):
            self.sent.append(a)
        monkeypatch.setattr(main.decky, "emit", emit)
        monkeypatch.setattr(main.batterytest, "Load", NoLoad)
        self.w = World(tmp_path, monkeypatch)
        battery(self.w, 80, -10)
        self.show(6)

    def show(self, watts):
        put(self.w.root, "/sys/class/hwmon/hwmon0/temp1_input", round(self.temp * 1000))
        put(self.w.root, "/sys/class/hwmon/hwmon1/power1_input", round(watts * 1e6))

    async def run(self, seconds):
        for _ in range(seconds):
            watts = self.p.ct.load.target or 6
            self.temp += (23 + self.per_watt * watts - self.temp) / 20
            self.show(watts)
            await self.w.run(1)
            if self.p.ct.last:
                break
        await self.w.run(5)

    async def begin(self):
        self.p = await self.w.start()
        await self.w.run(3)
        await self.p.set_game_mode("indie")
        await self.w.run(30)
        self.before = (self.p.power.mode(), self.p.now.data, self.p.settings["sets"])
        assert await self.p.start_cooling_test() == "started"
        assert await self.p.start_cooling_test() == "busy" and await self.p.prepare_battery_test() == "busy"
        return self.p

    def all_back(self):
        return (self.p.power.mode(), self.p.now.data, self.p.settings["sets"]) == self.before and not self.p.ct.load.on


@pytest.mark.parametrize("per_watt, grade", [(2.0, "good"), (3.4, "bad")])
def test_in_the_app(tmp_path, monkeypatch, per_watt, grade):
    async def go():
        h = Heat(tmp_path, monkeypatch, per_watt)
        p = await h.begin()
        await h.run(60)
        view = (await p.get_state())["cooling_test"]
        assert view["part"] == "low" and 0 < view["done"] < 1 and p.ct.load.on
        assert p.fan.requested == ct.FAN and abs(p.rpm - 6000) < 100 and p.power.mode() != h.before[0]
        assert (await p.battery_test_timers())["awake"]
        await h.run(700)
        view = (await p.get_state())["cooling_test"]
        assert view["part"] is None and view["result"]["grade"] == grade and h.all_back()
        assert [a[1] for a in h.sent if a[0] == "cooling_test"][:2] == ["started", "high"]
        h.temp = 45
        h.show(6)
        await h.w.run(30)
        assert p.rpm < 3000 and not (await p.battery_test_timers())["awake"]
        assert await p.cooling_cleaned(True) and (await p.get_state())["cooling_test"]["result"]["cleaned"]
        await p._unload()
    asyncio.run(go())


@pytest.mark.parametrize("how", ["plugged", "game", "cancelled", "changed", "slept", "fan", "interrupted"])
def test_everything_goes_back(tmp_path, monkeypatch, how):
    async def go():
        h = Heat(tmp_path, monkeypatch)
        p = await h.begin()
        await h.run(150)
        assert p.ct.part == "high"
        if how == "plugged":
            battery(h.w, 80, 20, plugged=True)
        elif how == "game":
            await p.set_running_game(570, "Dota")
        elif how == "cancelled":
            await p.stop_cooling_test()
        elif how == "changed":
            await p.set_game_mode("middle")
        elif how == "slept":
            h.w.asleep += 600
        elif how == "fan":
            h.w.ec.ignores = 40
        else:
            await p._unload()
            assert not p.ct.load.on and h.w.ec.switch() == 0 and p.ct.last["reason"] == how
            return
        await h.w.run(200 if how == "fan" else 6)
        assert p.ct.last == {"reason": how, "result": False} and not p.ct.results and not p.ct.load.on
        assert p.now.data["power"] == ("middle" if how == "changed" else "indie")
        assert how == "changed" or p.power.mode() == h.before[0]
        await p._unload()
    asyncio.run(go())


def test_not_before_everything_is_right(tmp_path, monkeypatch):
    async def go():
        h = Heat(tmp_path, monkeypatch)
        h.p = p = await h.w.start()
        battery(h.w, 80, 20, plugged=True)
        await h.w.run(3)
        view = (await p.get_state())["cooling_test"]
        assert view["ready"] == {"unplugged": False, "battery": True, "game": True, "cool": True}
        assert await p.start_cooling_test() == "not_ready"
        await p._unload()
    asyncio.run(go())
