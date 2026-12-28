"""Before and after cleaning the fan, on a pretend handheld that gathers dust."""

import copy
import json
import random

import pytest
from test_fantune import degrees_per_watt
from test_lab import ANSWERS, Run, go, on_a_test_version  # noqa: F401

from steamy import cleaned, lab

DUSTY = {**ANSWERS, "fan": "dusty"}
CLEANED = {**ANSWERS, "cleaned": True}


class Dusty(Run):
    dust, room = 1.0, 21

    async def second(self):
        watts = self.p.tune.load.watts()
        self.temp += (self.room + self.dust * degrees_per_watt((self.p.rpm or 1500) / 75) * watts - self.temp) / 25
        self.show(watts)
        await self.w.run(1)

    async def heat(self, answers):
        assert await self.p.run_tests("heat", answers) == "started"
        await self.until_over()
        assert self.p.done[0]["test"] == "heat"
        return (await self.p.lab_state())["cleaned"]


def test_dusty_then_cleaned(tmp_path, monkeypatch):
    async def work():
        h = Dusty(tmp_path, monkeypatch)
        h.dust = 1.2
        assert await h.begin("rest") == "started"
        await h.until_over()
        p = h.p
        assert (await p.lab_state())["cleaned"] == {"earlier": None, "marked": None, "result": None}      # nothing in it to compare
        view = await h.heat(DUSTY)
        first = p.recorder.last["at"]
        assert view == {"earlier": first, "marked": None, "result": None} and p.recorder.last["compared"] is None
        p.recorder.last["sent"] = True
        # No cleaning: nothing is said.
        monkeypatch.setattr(cleaned.os, "fsync", lambda f: None)
        h.dust = 1.0
        monkeypatch.setattr("steamy.results.time.time", lambda: first + 5000)
        view = await h.heat(ANSWERS)
        assert view["result"] is None and view["marked"] is False
        # They had chosen wrong.
        p.recorder.last["sent"] = True
        assert await p.mark_cleaned(True)
        run = p.recorder.last
        found = (await p.lab_state())["cleaned"]["result"]
        assert found["verdict"] == "better" and found["warmer"] < -4 and abs(found["faster"]) < 3, found
        assert found["same_heat"]["now"] < found["same_heat"]["before"]
        assert run["compared"] == found and run["answers"]["cleaned"] and not run["sent"] and found["before"] == first
        assert await p.mark_cleaned(False) and p.recorder.last["compared"] is None
        # A warmer room is not dust.
        h.room, h.temp = 24, 30
        monkeypatch.setattr("steamy.results.time.time", lambda: first + 9000)
        view = await h.heat({**CLEANED, "room_f": 74})
        assert view["result"]["verdict"] == "same", view
        assert view["result"]["before"] == first + 5000
        # It is all there after a restart, also when the reports are gone.
        again = cleaned.Cleaned(p.cleaned.path)
        assert again.view() == json.loads(json.dumps(view))
        await p._unload()
    go(work)


def test_runs_of_the_version_before(tmp_path, monkeypatch):
    async def work():
        h = Dusty(tmp_path, monkeypatch)
        assert await h.begin("heat") == "started"
        await h.until_over()
        run = h.p.recorder.last
        del run["compared"]
        assert cleaned.Cleaned(str(tmp_path / "none"), [run]).earlier == run["at"]
        assert cleaned.Cleaned(str(tmp_path / "none"), [{}, {"columns": []}]).earlier is None
        await h.p._unload()
    go(work)


def kept(at=1, more=0.0, rpm=1.0, fans=True, watts=1.0, charger=0, cut=(), yes=False, **answers):
    """A run, with everything `more` degrees warmer and the fan `rpm` times as fast."""
    stages = {}
    for target, fan, temp in ((15, 80, 56), (15, 50, 62), (15, 30, 70), (22, 100, 64), (22, 70, 69), (22, 50, 75)):
        name = f"{target} W, {fan}"
        stages[name] = {"target": target, "fan": fan if fans else "device", "temp": temp + more, "watts": watts and min(20, target) * watts,
                        "rpm": rpm and round(fan * 75 * rpm), "cut": name in cut, "charger": charger}
    return {"at": at, "version": "x", "cleaned": yes, "bios": "A", "answers": {**ANSWERS, **answers}, "stages": stages}


@pytest.mark.parametrize("after,said", [
    ({"more": -6}, "better"), ({"more": 6}, "worse"), ({"more": -2}, "same"), ({"more": 2}, "same"),
    ({"more": 0, "rpm": 0.8, "fans": False}, "better"), ({"more": -5, "rpm": 0.9, "fans": False}, "better"),
    ({"more": -5, "rpm": 1.2, "fans": False}, "unclear"), ({"more": 0, "rpm": 1.2, "fans": False}, "worse"), ({"more": 5, "rpm": 0.8, "fans": False}, "unclear"),
    ({"more": 5.5, "room_f": 79}, "same"), ({"more": 0, "room_f": 79}, "better"),
])
def test_what_it_says(after, said):
    assert cleaned.compare(kept(fans=after.get("fans", True)), kept(2, **after))["verdict"] == said


@pytest.mark.parametrize("after,why", [
    ({"room_f": 85}, ["room"]), ({"place": "flat"}, ["place"]), ({"cover": "case"}, ["cover"]), ({"charger": 1}, ["charger"]),
    ({"watts": 0.7}, ["few"]), ({"watts": None}, ["few"]),
])
def test_what_cannot_be_compared(after, why):
    found = cleaned.compare(kept(), kept(2, more=-9, **after))
    assert found["why"] == why and found["verdict"] is None and "warmer" not in found


def test_no_sensor_for_the_watts_or_the_fan():
    assert cleaned.compare(kept(watts=None), kept(2, more=-4, watts=None))["verdict"] == "same"
    found = cleaned.compare(kept(rpm=None, fans=False), kept(2, more=-6, rpm=None, fans=False))
    assert found["verdict"] == "better" and found["faster"] is None and found["same_heat"] is None


def test_same_heat():
    assert cleaned.compare(kept(), kept(2, more=-4))["same_heat"] == {"watts": 15, "before": 3750, "now": 3000, "less": False}
    assert cleaned.compare(kept(), kept(2, more=-9))["same_heat"] == {"watts": 15, "before": 3750, "now": 2250, "less": True}


def test_too_hot_only_before():
    before = kept(cut=("15 W, 30", "22 W, 50"))
    found = cleaned.compare(before, kept(2, more=-6))
    assert found["verdict"] == "better" and [r["cut"] for r in found["rows"]].count([True, False]) == 2
    assert len(cleaned.compare(before, kept(2, cut=("22 W, 50",)))["rows"]) == 5


def test_which_two(tmp_path):
    c = cleaned.Cleaned(str(tmp_path / "x"))
    c.kept = [kept(1, 6), kept(2, 6, charger=1), kept(3, yes=True), kept(4)]
    assert c.result()["before"] == 1 and c.result()["after"] == 3      # the second one was charging
    c.kept += [kept(5, 6), kept(6, yes=True)]
    assert c.result()["before"] == 5
    c.kept = [kept(1, 6), kept(2, 0, charger=1, yes=True), kept(3, 0, yes=True)]
    assert c.result()["verdict"] is None and c.result()["before"] == 2      # none from before another cleaning


def test_chance_is_not_called_a_result():
    """The same handheld twice: each stage a degree or so off, the fan a few percent, the room guessed 2°F wrong."""
    dice, wrong, missed = random.Random(1), 0, 0
    for _ in range(4000):
        def seen(more, at):
            one = copy.deepcopy(kept(at, more + dice.gauss(0, 0.7)))
            for s in one["stages"].values():
                s["temp"] += dice.gauss(0, 1)
                s["watts"] *= dice.gauss(1, 0.02)
                s["rpm"] = round(s["rpm"] * dice.gauss(1, 0.03))
            one["answers"]["room_f"] += round(dice.gauss(0, 1.5))
            return one
        wrong += cleaned.compare(seen(0, 1), seen(0, 2))["verdict"] in ("better", "worse")
        missed += cleaned.compare(seen(6, 1), seen(0, 2))["verdict"] != "better"
    # Rather no answer too often than a cleaning praised that did nothing.
    assert wrong < 200 and missed < 400, (wrong, missed)


def test_the_answer():
    assert lab.answers(CLEANED) == CLEANED and lab.answers({**ANSWERS, "cleaned": "x"}) == ANSWERS
