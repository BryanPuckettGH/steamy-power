"""The cooling test: does the heat still get out as well as it should, or is it time to clean the fan?

One temperature says little, because the room counts as much as the dust. So this measures twice,
with the fan at the same speed: with a little work for the processor, and with a lot. How many
degrees each extra watt adds is what the cooler is worth, and the room drops out of it.

What a clean original Legion Go should have is worked out from what others published, all with
Lenovo's own fan speeds and a room taken as 23 degrees:
  * laptopmedia.com, only the processor busy: 67 degrees at 22 W for minutes, so 2.0 per watt
  * hothardware.com, a game: under 80 degrees at 27 W, so under 2.1
  * an owner on gaming.lenovo.com, a game at 20 W: 85 degrees full of dust, so 3.1, and 65 to 68
    after cleaning, so 2.2
Three sources and one dusty unit are not many. So there is a wide "cannot tell" between good and
bad, and an owner's own test right after cleaning is the better thing to compare with.

It is about dust, which handhelds collect within a year. Old thermal paste looks the same from here
but is rare, so it is only named when a test right after cleaning is still bad.
"""

import json
import os
import time

from .fan import RPM_PER_LEVEL

MODELS = ("go1",)            # nobody published enough about the others
CHOICE = "aaa"               # 20 W: the most the processor may take while it runs
LOW_W, HIGH_W = 8.0, 18.0    # used by the processor chip
# Percent. Lenovo's chip never turns the fan slower than about this once it is hot, so a quieter
# one would speed up in the middle of the test. See HOT_FLOOR in fan.py.
FAN = 80
STEPS = [FAN, FAN, FAN, FAN, FAN, 100]
STOP_C = 82                  # the fan speeds up from 80 on, and more is not needed to know
STOP_S = 3                   # in a row, because the sensor jumps from second to second
NEVER_C = 88                 # at once
WARM_C = 60                  # too warm to start
LEAST_BATTERY = 30           # percent
LEAST_S = {"low": 120, "high": 180}
MOST_S = {"low": 300, "high": 420}
WINDOW_S = 60                # the last minute of each part is what counts
STILL = 0.5                  # degrees between its two halves: it has settled
DRIFTS = 1.5                 # and with more than this at the end of the longest wait, it never did
LEAST_MORE_W = 6             # between the two parts, or the difference says nothing
FASTER = 0.15                # of the asked speed: this fan did its own thing
GOOD, BAD = 2.3, 2.7         # degrees per watt
CHANGED = 0.15               # of the earlier result. Less is chance
WARMEST_C = 35               # a room, for a handheld that got too hot to finish
WARM_PLACE_C = 42            # what would be left without any work: the room, and what the device adds
LONGEST_S = 5                # between two looks. More than that: it slept, or stood still
KEEP = 10


def mean(values):
    return sum(values) / len(values)


def ready(s, game):
    """{what has to be right before it starts: whether it is}, in the order of the checklist."""
    percent, temp = s.get("battery_pct"), s.get("control_temp")
    return {"unplugged": not s.get("ac_online"), "battery": percent is not None and percent >= LEAST_BATTERY,
            "game": not game, "cool": temp is not None and temp < WARM_C}


class CoolingTest:
    """`part`: None, "low" or "high"."""

    def __init__(self, folder, load, log=None):
        self.path, self.load, self.log = os.path.join(folder, "cooling-tests.json"), load, log or (lambda msg: None)
        self.part, self.last = None, None      # `last`: how the newest one ended, also without a result
        try:
            with open(self.path) as f:
                kept = json.load(f)
            self.results = [r for r in kept if isinstance(r, dict) and "per_watt" in r and "at" in r][-KEEP:]
        except (OSError, ValueError, TypeError):
            self.results = []

    @property
    def running(self):
        return self.part is not None

    def begin(self, now):
        self.began, self.last = now, None
        self.low = None
        self._next("low", now)
        self.load.start()

    def _next(self, part, now):
        self.part, self.since, self._seen, self.rows = part, now, now, []

    def look(self, now, s, rpm=None, game=False, fan_lost=False):
        """Once a second. Returns "high" when the second part begins, or the reason of the end."""
        if not self.running:
            return None
        past, self._seen = now - self._seen, now
        temp, watts = s.get("control_temp"), s.get("apu_w")
        for why, true in (("slept", past > LONGEST_S), ("plugged", s.get("ac_online")), ("game", game), ("fan", fan_lost),
                          ("unreadable", temp is None or watts is None)):
            if true:
                return self.end(why)
        self.rows = [r for r in self.rows if now - r[0] < WINDOW_S] + [(now, temp, watts, rpm)]
        lately = min(r[1] for r in self.rows[-STOP_S:])
        if temp >= NEVER_C or len(self.rows) >= STOP_S and lately >= STOP_C:
            return self._hot(lately)
        self.load.steer(watts, False, LOW_W if self.part == "low" else HIGH_W)
        lasted = now - self.since
        if lasted < LEAST_S[self.part]:
            return None
        drift = abs(self._drift())
        if drift > STILL and lasted < MOST_S[self.part]:
            return None
        if drift > DRIFTS:
            return self.end("unsettled")
        now_seen = self._average()
        if self.part == "low":
            self.low = now_seen
            self._next("high", now)
            return "high"
        return self._result(now_seen, "finished")

    def _drift(self):
        half = len(self.rows) // 2
        return mean([r[1] for r in self.rows[half:]]) - mean([r[1] for r in self.rows[:half]])

    def _average(self):
        speeds = [r[3] for r in self.rows if r[3] is not None]
        return {"temp": round(mean([r[1] for r in self.rows]), 1), "watts": round(mean([r[2] for r in self.rows]), 1),
                "rpm": round(mean(speeds)) if speeds else None}

    def _hot(self, temp):
        """So hot already that the end is not needed. A clean one does not get there with these watts, not
        even in a very warm room. The number is the least it can be, because it was still rising."""
        if self.part == "low":
            return self.end("hot")
        self.rows = self.rows[-5:]
        seen, low = {**self._average(), "temp": temp}, self.low
        if seen["watts"] - low["watts"] < LEAST_MORE_W:
            return self.end("hot")
        return self._result(seen, "hot", max((at["temp"] - WARMEST_C) / at["watts"] for at in (low, seen)))

    def _result(self, high, reason, least=0):
        low, more = self.low, high["watts"] - self.low["watts"]
        if more < LEAST_MORE_W:
            return self.end("load")
        asked = FAN * RPM_PER_LEVEL
        if reason == "finished" and any(at["rpm"] and abs(at["rpm"] - asked) > asked * FASTER for at in (low, high)):
            return self.end("fan")
        per_watt = max(least, (high["temp"] - low["temp"]) / more)
        self.results = (self.results + [{
            "at": round(time.time()), "reason": reason, "per_watt": round(per_watt, 2), "low": low, "high": high,
            "rest": round(low["temp"] - per_watt * low["watts"]), "cleaned": False}])[-KEEP:]
        self._save()
        return self.end(reason, True)

    def end(self, reason, result=False):
        self.load.stop()
        self.part, self.last = None, {"reason": reason, "result": result}
        return reason

    def cleaned(self, yes):
        """The owner says that the newest test was right after cleaning."""
        if not self.results:
            return False
        self.results[-1]["cleaned"] = bool(yes)
        return self._save()

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w") as f:
                json.dump(self.results, f)
            os.replace(self.path + ".tmp", self.path)
            return True
        except OSError as e:
            self.log(f"could not save the cooling test: {e}")
            return False

    def view(self, now):
        newest = self.results[-1] if self.results else None
        return {"part": self.part, "last": self.last,
                "done": self.running and round(min(1, self._done(now)), 2),
                "result": newest and {**newest, **judge(self.results)},
                "older": [{"at": r["at"], "per_watt": r["per_watt"], "cleaned": r["cleaned"]} for r in self.results[-4:-1]][::-1]}

    def _done(self, now):
        """How far it is, if both parts take the shortest time."""
        whole, lasted = sum(LEAST_S.values()), min(now - self.since, LEAST_S[self.part])
        return (lasted if self.part == "low" else LEAST_S["low"] + lasted) / whole


def judge(results):
    """What the newest one means. `change`: percent more (or less) degrees per watt than
    the owner's last test after cleaning, or else than the test before."""
    new, before = results[-1], results[:-1]
    grade = "good" if new["per_watt"] <= GOOD else "bad" if new["per_watt"] >= BAD else "unsure"
    if new["reason"] == "hot":
        grade = "bad"
    clean = [r for r in before if r["cleaned"]]
    other = clean[-1] if clean and not new["cleaned"] else before[-1] if before else None
    # A test that was stopped for heat ran no full course: it proves "worse", but no number.
    change = None if other is None or other["per_watt"] <= 0 or "hot" in (new["reason"], other["reason"]) else (
        round((new["per_watt"] / other["per_watt"] - 1) * 100))
    if change is not None and clean and other is clean[-1] and not new["cleaned"] and grade != "bad" and change >= CHANGED * 100:
        grade = "worse"         # than it was when clean. That is surer than a number from somebody else
    return {"grade": grade, "paste": grade == "bad" and new["cleaned"], "warm_place": new["rest"] >= WARM_PLACE_C,
            "change": change, "than": None if change is None else "clean" if other["cleaned"] else "before",
            "differs": change is not None and abs(change) >= CHANGED * 100}
