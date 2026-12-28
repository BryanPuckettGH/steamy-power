"""The tests of a test version, on a pretend handheld."""

import asyncio
import json

import pytest
from handheld_sim import CODES, PP
from test_fantune import Heat, degrees_per_watt
from test_handhelds import files
from world import World
from test_charging import battery

import main

from steamy import lab


ANSWERS = {"room_f": 69, "place": "upright", "fan": "clean", "cover": "none"}


class Run(Heat):
    async def begin(self, which, percent=80):
        self.p = p = await self.w.start()
        battery(self.w, percent, -10)
        await self.w.run(3)
        await p.set_game_mode("indie")
        await self.w.run(30)
        self.before = p.power.mode(), p.now.data, p.settings["sets"]
        return await p.run_tests(which, ANSWERS)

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
    monkeypatch.setattr(main, "own_version", lambda: "3.9.0-alpha.4")


def go(work):
    asyncio.run(work())


def test_everything_in_one_go(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("all") == "started"
        p = h.p
        assert await p.run_tests("fan", ANSWERS) == "busy" and await p.download_version("stable") == {"error": "testing"}
        seen = await h.until_over()
        assert p.recorder.last["ended"] == "finished" and p.recorder.last["left"] == []
        assert ("device", "own fan, 12 W", None) in {s[:3] for s in seen} and max(s[3] for s in seen) < 35 * 60
        assert [a[1:] for a in h.sent if a[0] == "lab_page"][-2:] == [(False,), (True,)]
        # The pretend handheld's own control never turns the fan up, so that one gets hot and is ended.
        assert [(d["test"], d["ended"]) for d in p.done] == [(t, "hot" if t == "device" else "finished") for t in lab.ALL]
        assert p.done[1]["points"] and h.all_back()
        for v in (20, 30, 40, 50, 60, 70, 80):
            assert ("fan", f"fan {v}%", v) in {s[:3] for s in seen}
        assert not (await p.battery_test_timers())["awake"]
        run = p.recorder.last
        assert run["answers"] == ANSWERS == (await p.lab_state())["answers"]
        columns = {c: i for i, c in enumerate(run["columns"])}
        assert {r[columns["test"]] for r in run["rows"]} == {None, *lab.ALL} and run["rows"][-1][0] < 2300
        assert {r[columns["page"]] for r in run["rows"]} >= {1}
        w18 = [r[columns["apu_w"]] for r in run["rows"] if r[columns["part"]] == "18 W steady"][-10:]
        assert all(abs(w - 18) < 1.5 for w in w18)
        assert run["report"]["device"] and run["report"]["power"]["rails"] and len(json.dumps(run)) < 3_000_000
        numbers = await p.lab_numbers()
        assert {r[0] for r in numbers["rows"]} == set(lab.ALL) and len(numbers["rows"]) < 75 and len(numbers["profile"]) == 4
        assert run["numbers"] and len(run["names"]) == len(run["numbers"][-1][1]) and run["report"]["power before the tests"]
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
        assert "something moves" in [s[1] for s in seen] and [d["ended"] for d in h.p.done] == ["finished"] * 2 and h.all_back()
        assert await h.p.run_tests("heat", ANSWERS) == "started"
        for _ in range(20):
            await h.second()
        assert h.p.fan.requested == 50 and await h.p.stop_tests() and h.p.done == [{"test": "heat", "ended": "cancelled"}]
        await h.w.run(14)
        assert h.all_back() and len(h.p.recorder.unsent()) == 2
        # Stopped in the break between two.
        assert await h.p.run_tests("all", ANSWERS) == "started"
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
        assert await h.p.run_tests("fan", ANSWERS) == "game"
        await h.p._unload()
    go(work)


@pytest.mark.parametrize("which, percent, said", [("all", 39, "battery_all"), ("fan", 40, "started"), ("fan", 10, "battery"), ("x", 80, "unavailable")])
def test_before_it_starts(tmp_path, monkeypatch, which, percent, said):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin(which, percent) == said
        await h.p._unload()
    go(work)


def test_it_goes_on_where_it_stopped(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("all") == "started"
        p = h.p
        while len(p.done) < 1:
            await h.second()
        for _ in range(70):     # into the next one, and saved in between
            await h.second()
        again = main.results.Recorder(p.sys, p.recorder.path)       # as if everything went off here
        assert again.last["ended"] == "interrupted" and again.last["left"] == list(lab.ALL[1:]) and again.last["summary"]
        await p.on_suspend()
        await p.on_resume()
        for _ in range(30):
            await h.w.run(1)
            if not (await p.lab_state())["finishing"]:
                break
        assert p.recorder.last["left"] == list(lab.ALL[1:]) and (await p.lab_state())["left"] == len(lab.ALL) - 1
        assert await p.run_tests("left", ANSWERS) == "started" and list(p.todo) == list(lab.ALL[1:])
        await p.stop_tests()
        await p._unload()
    go(work)


def test_a_fault_does_not_stop_the_others(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("heat") == "started"
        p, look = h.p, lab.Lab.look

        def broken(self, now, s, *a):
            if self.test == "heat":
                raise ValueError("no")
            return look(self, now, s, *a)
        monkeypatch.setattr(lab.Lab, "look", broken)
        h.temp = 45
        await h.until_over()
        assert [(d["test"], d["ended"]) for d in p.done] == [("heat", "error"), ("load", "finished"), ("power", "finished"), ("heat", "error")]
        assert h.all_back() and not p.fan.gave_up
        await p._unload()
    go(work)


def test_the_charger_only_repeats_the_test(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("graphics") == "started"
        await h.second()
        await h.second()
        h.p.lab.end("charger")
        h.p._ended("graphics", "charger")
        assert list(h.p.todo) == ["graphics"]
        h.p._tries["graphics"] = 2
        h.p.todo.clear()
        h.p._ended("graphics", "charger")
        assert not h.p.todo and h.p._tests_left() == ["graphics"]
        await h.p._unload()
    go(work)


def test_a_phone_in_the_same_wifi():
    async def work():
        async def get(path):
            reader, writer = await asyncio.open_connection("127.0.0.1", 18765)
            writer.write(f"GET {path} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            answer = await reader.read()
            writer.close()
            return answer
        h = main.handout.Handout(lambda: [{"rows": [1, 2]}], lambda: "127.0.0.1", 18765)
        assert await h.start() and h.url == f"127.0.0.1:18765/{h.code}"
        assert b"404" in (await get("/0000")).splitlines()[0] and not h.fetched
        answer = await get(f"/{h.code}")
        assert json.loads(answer.partition(b"\r\n\r\n")[2]) == [{"rows": [1, 2]}] and h.fetched
        await h.stop()
        with pytest.raises(OSError):
            await get(f"/{h.code}")
        assert not await main.handout.Handout(list, lambda: None).start()
    go(work)


@pytest.mark.parametrize("code", [c for c in CODES if c != "83E1"])
def test_other_handhelds(tmp_path, monkeypatch, code):
    async def work():
        w = World(tmp_path, monkeypatch, code=code)
        monkeypatch.setattr(main.batterytest, "Load", Load)
        p = await w.start()
        await w.run(30)
        stages, can = p._lab_tests()
        assert lab.PROFILE not in can and "fan" not in can and ("power" in can) == p.power.works()
        before = everything_there(w)
        if code == "MS-1T8K":      # it starts in a mode that it does not take back
            before[f"{PP}/profile"] = b"balanced"
        written = []
        write = p.sys.write
        monkeypatch.setattr(p.sys, "write", lambda path, value: written.append(path) or write(path, value))
        assert await p.run_tests("fan", ANSWERS) == "unavailable"
        assert await p.run_tests("all", ANSWERS) == "started", p.sensors
        for _ in range(2600):
            await w.run(1)
            if not p._testing():
                break
        await w.run(20)
        assert [(d["test"], d["ended"]) for d in p.done] == [(t, "finished") for t in can]
        assert not [f for f in written if "fan" in f or "pwm" in f], written
        if not p.power.works():
            assert not written
        assert everything_there(w) == before
        assert (await p.lab_numbers())["rows"] and p.recorder.last["report"]["device"]["model"]
        assert (await p.lab_state())["cleaned"]["earlier"] == p.recorder.last["at"] and len(p.cleaned.kept[0]["stages"]) == 3
        assert "SECRET" not in json.dumps(p.recorder.last) and "rows" in await p.lab_report()
        await p._unload()
    go(work)


def everything_there(w):
    return {k: v for k, v in files(w).items() if not k.startswith("/proc")}


@pytest.mark.parametrize("stop", [False, True])
def test_the_diagnostic_in_the_normal_version(tmp_path, monkeypatch, stop):
    """Sent by itself at its end, and never when it was stopped."""
    got, told = [], []
    monkeypatch.setattr(main, "own_version", lambda: "3.9.999")
    monkeypatch.setattr(main.results.update, "get", lambda path: b"https://box.example.workers.dev")
    monkeypatch.setattr(main.results, "post", lambda address, run, model: got.append(dict(run)))

    async def work():
        h = Run(tmp_path, monkeypatch)
        real = main.decky.emit

        async def emit(event, *a):
            if event == "diagnostic":
                told.append(*a)
            return await real(event, *a)
        monkeypatch.setattr(main.decky, "emit", emit)
        assert await h.begin("fan") == "started"
        await h.p.stop_tests()
        await h.w.run(14)
        assert h.p.recorder.last is None and not told       # nobody agreed to anything
        assert await h.p.run_tests("diagnostic", ANSWERS, True) == "started"
        view = (await h.p.get_state(None))["diagnostic"]
        assert view["running"] and view["left_s"] > 600
        if stop:
            for _ in range(200):
                await h.second()
            await h.p.stop_tests()
            await h.w.run(30)
        else:
            assert "closed" not in {t for t, *_ in await h.until_over()}
            await h.w.run(5)
        for _ in range(20):
            await asyncio.sleep(0.01)
        view, last = await h.p.get_state(None), await h.p.results_state()
        assert not view["diagnostic"]["running"] and view["diagnostic"]["sent"] is not stop
        assert last["run"]["complete"] is not stop and last["unsent"] == (1 if stop else 0)
        assert told == ["cancelled" if stop else "finished"] and len(got) == (0 if stop else 1)
        if stop:
            assert (await h.p.lab_state())["left"]
            assert await h.p.send_results("")
        await h.p._unload()
    go(work)


def test_the_invitation_comes_once(tmp_path, monkeypatch):
    async def work():
        p = await Run(tmp_path, monkeypatch).w.start()
        asked = lambda s: (s["diagnostic"]["invite"], s["diagnostic"]["measured"])
        assert asked(await p.get_state(None)) == (True, True)
        await p.invited()
        assert asked(await p.get_state(None)) == (False, True)
        await p._unload()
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
    t.begin("heat", 0, False)

    def look(now, temp):
        return t.look(now, {"control_temp": temp, "apu_w": 15, "ac_online": False})
    news = [look(n, 79) for n in range(1, 5)]
    assert news == [None, None, "next", None] and t.cooling and t.fan == 100 and t.load.share == 0 and t.target is None
    assert look(5, 59) == "next" and t.at == 1 and not t.cooling
    assert look(6, 89) == "hot" and not t.running and not t.load.on


@pytest.mark.parametrize("wrong", [None, {}, {**ANSWERS, "fan": "x"}, {**ANSWERS, "room_f": 300}, {**ANSWERS, "room_f": "69"}])
def test_answers(wrong):
    assert lab.answers(wrong) is None and lab.answers({**ANSWERS, "name": "x"}) == ANSWERS


def looks(test="heat"):
    t = lab.Lab(Load())
    t.begin(test, 0, False)
    return t, lambda now, temp=50, **kw: t.look(now, {"control_temp": temp, "apu_w": 8, "ac_online": False}, **kw)


def test_one_late_look_or_a_missing_number_ends_nothing():
    t, look = looks()
    assert look(1) is None and look(30) is None and t.running
    assert [look(n, None) for n in range(31, 35)] == [None] * 4 and look(35) is None
    assert [look(n, None) for n in range(36, 42)] == [None] * 5 + ["unreadable"]


def test_a_fan_that_does_not_follow_costs_one_part():
    t, look = looks()
    assert look(1, fan_lost=True) == "next" and t.at == 1 and look(2) is None
    assert look(3, fan_lost=True) == "next" and look(4, fan_lost=True) == "fan"


def test_a_fan_lost_in_the_real_thing(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("heat") == "started"
        for _ in range(5):
            await h.second()
        h.p.fan.give_up("mismatch")
        await h.second()
        assert h.p.lab.at == 1 and h.p.fan.gave_up is None
        await h.until_over()
        assert h.p.done[0] == {"test": "heat", "ended": "finished"} and h.all_back()
    go(work)


def test_a_late_look_in_the_fan_profile(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("all") == "started"
        while not h.p.tune.running:
            await h.second()
        h.p.tune.end("slept")
        await h.second()
        assert h.p.done[-1]["ended"] == "stalled" and h.p.todo[-1] == lab.PROFILE and h.p.lab.test == "heat"
        await h.p.stop_tests()
        await h.p._unload()
    go(work)


def test_who_draws(tmp_path):
    from steamy import hw
    for pid, name, client, ns in ((10, "gamescope", 1, 500), (11, "steamwebhelper", 2, 70), (12, "steamwebhelper", 2, 70), (13, "bash", 3, None)):
        folder = tmp_path / f"proc/{pid}/fdinfo"
        folder.mkdir(parents=True)
        (tmp_path / f"proc/{pid}/comm").write_text(name + "\n")
        (folder / "5").write_text("pos:\t0\n" + (f"drm-pdev:\t0000:c2:00.0\ndrm-client-id:\t{client}\ndrm-engine-gfx:\t{ns} ns\n" if ns else ""))
    supply = tmp_path / "sys/class/power_supply/BAT0"
    supply.mkdir(parents=True)
    (supply / "voltage_now").write_text("1")
    (supply / "serial_number").write_text("SECRET")
    s = hw.Sys(str(tmp_path))
    assert lab.graphics_time(s) == {"gamescope": 500, "steamwebhelper": 70}
    assert lab.details(s, "/home/x")["power supplies"] == {"BAT0/voltage_now": "1"}


def test_the_short_run(tmp_path, monkeypatch):
    async def work():
        h = Run(tmp_path, monkeypatch)
        assert await h.begin("short") == "started"
        p, modes = h.p, {}
        for _ in range(900):
            await h.second()
            if p.lab.running and p.lab.stage["name"].endswith("after most power"):
                modes[p.lab.stage["name"]] = p.power.mode()
            if not p._testing():
                break
        await h.w.run(14)
        assert [(d["test"], d["ended"]) for d in p.done] == [("limits", "finished"), ("rest", "finished"), ("graphics", "finished")]
        assert modes == {"Indie after most power": "low-power", "middle after most power": "balanced"} and h.all_back()
        await p._unload()
    go(work)
