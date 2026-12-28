"""The tests of a test version, on a pretend handheld."""

import asyncio
import json

import pytest
from test_fantune import Heat, degrees_per_watt
from test_charging import battery

import main

from steamy import lab


class Run(Heat):
    async def begin(self, which, percent=80):
        self.p = p = await self.w.start()
        battery(self.w, percent, -10)
        await self.w.run(3)
        await p.set_game_mode("indie")
        await self.w.run(30)
        self.before = p.power.mode(), p.now.data, p.settings["sets"]
        return await p.run_tests(which)

    async def until_over(self, seconds=3000):
        seen = []
        for _ in range(seconds):
            await self.second()
            state = await self.p.lab_state()
            seen.append((state["test"], state["part"], self.p.fan.requested, state["left_s"]))
            if not state["testing"]:
                break
        await self.w.run(14)
        return seen

    async def second(self):
        watts = self.p.tune.load.watts()
        self.temp += (23 + degrees_per_watt((self.p.rpm or 1500) / 75) * watts - self.temp) / 25
        self.show(watts)
        await self.w.run(1)


@pytest.fixture(autouse=True)
def on_a_test_version(monkeypatch):
    monkeypatch.setattr(main, "own_version", lambda: "3.9.0-alpha.2")


def go(work):
    asyncio.run(work())


def test_everything_in_one_go(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("all") == "started"
        p = h.p
        assert await p.run_tests("fan") == "busy" and await p.download_version("stable") == {"error": "testing"}
        seen = await h.until_over()
        assert [d["test"] for d in p.done] == list(lab.ALL) and all(d["ended"] == "finished" for d in p.done), p.done
        assert p.done[-1]["points"] and h.all_back()
        for v in (20, 30, 40, 50, 60, 80, 100):
            assert ("fan", f"fan at {v}%", v) in {s[:3] for s in seen}
        assert not (await p.battery_test_timers())["awake"]
        run = p.recorder.last
        columns = {c: i for i, c in enumerate(run["columns"])}
        assert {r[columns["test"]] for r in run["rows"]} == {None, *lab.ALL} and run["rows"][-1][0] < 1700
        assert {r[columns["page"]] for r in run["rows"]} >= {1}
        w18 = [r[columns["apu_w"]] for r in run["rows"] if r[columns["part"]] == "18 W"][-10:]
        assert all(abs(w - 18) < 1.5 for w in w18)
        assert run["report"]["device"] and run["report"]["power"]["rails"] and len(json.dumps(run)) < 900_000
        await p._unload()
    go(work)


def test_one_at_a_time_and_stop(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("rest") == "started"
        await h.second()
        await h.second()
        assert h.p.lab.own and h.p.now.data == h.before[1]
        seen = await h.until_over()
        assert "something moves on the screen" in [s[1] for s in seen] and [d["ended"] for d in h.p.done] == ["finished"] and h.all_back()
        assert await h.p.run_tests("cooling") == "started"
        for _ in range(20):
            await h.second()
        assert h.p.fan.requested == 80 and await h.p.stop_tests() and h.p.done == [{"test": "cooling", "ended": "cancelled"}]
        await h.w.run(14)
        assert h.all_back() and len(h.p.recorder.unsent()) == 2
        # Stopped in the break between two.
        assert await h.p.run_tests("all") == "started"
        while h.p.lab.running or not h.p.done:
            await h.second()
            if h.p.done:
                h.temp = 58
        assert await h.p.stop_tests() and h.p.done[-1] == {"test": "break", "ended": "cancelled"} and not (await h.p.lab_state())["testing"]
        await h.p._unload()
    go(work)


def test_a_game_ends_all_of_it(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("all") == "started"
        await h.second()
        await h.second()
        await h.p.set_running_game(5, "A game")
        await h.second()
        assert h.p.done == [{"test": "rest", "ended": "game"}] and not h.p.todo and not h.p.lab.load.on
        await h.w.run(14)
        assert "A game" not in json.dumps(h.p.recorder.last)
        assert await h.p.run_tests("fan") == "game"
        await h.p._unload()
    go(work)


@pytest.mark.parametrize("which, percent, said", [("all", 40, "battery_all"), ("fan", 40, "started"), ("fan", 10, "battery"), ("x", 80, "unavailable")])
def test_before_it_starts(tmp_path, monkeypatch, which, percent, said):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin(which, percent) == said
        await h.p._unload()
    go(work)


def test_never_in_a_normal_version(tmp_path, monkeypatch):
    async def work():
        monkeypatch.setattr(main, "own_version", lambda: "3.9.0")
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("fan") == "unavailable"
        await h.p._unload()
    go(work)


class Load:
    share, on = 0.0, False

    def start(self):
        self.on = True

    def stop(self):
        self.on, self.share = False, 0.0

    def steer(self, *a, **kw):
        self.share = 0 if a[1] else 1


def test_too_warm():
    t = lab.Lab(Load())
    t.begin("cooling", 0, False)

    def look(now, temp):
        return t.look(now, {"control_temp": temp, "apu_w": 15, "ac_online": False})
    news = [look(n, 79) for n in range(1, 5)]
    assert news == [None, None, "next", None] and t.cooling and t.fan == 100 and t.load.share == 0 and t.target is None
    assert look(5, 59) == "next" and t.at == 1 and not t.cooling
    assert look(6, 89) == "hot" and not t.running and not t.load.on
