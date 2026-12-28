"""Only in test versions: short tests that make the handheld do one thing after the other, while
results.py writes down what it does each second.

Nothing here can't be undone: a fan speed, the 20 W power choice, and work for the processor. The heat
limits are those of the fan profile test. A stage that gets too warm is cut short and cooled down first.
"""

from .fantune import LONGEST_S, NEVER_C, RUSH_C, STOP_S, steer
from .fan import STEP_TEMPS

COOL_C, COOL_S = 60, 90      # after a cut the next stage waits until it is this cool, but no longer than this
BREAK_C, BREAK_S = 55, 120   # the same between two tests


def stage(name, seconds, fan=None, watts=None, own=False, moving=False):
    """`own`: with the owner's own fan and power, nothing is changed. `moving`: the page shows something that turns."""
    return {"name": name, "seconds": seconds, "fan": fan, "watts": watts, "own": own, "moving": moving}


TESTS = {
    # Where do the watts come from when nobody plays?
    "rest": [stage("as it was", 25, own=True), stage("20 W allowed", 30, 30), stage("something moves on the screen", 30, 30, moving=True),
             stage("still again", 30, 30)],
    # Does it turn as fast as asked, up and down, also slowly?
    "fan": [stage(f"fan at {v}%", 15, v) for v in (20, 30, 40, 50, 60, 80, 100, 60, 40, 20)],
    # Is the load as steady as it should be?
    "load": [stage(f"{w} W", 30, 60, w) for w in (9, 12, 15, 18)] + [stage("no load", 20, 60)],
    # How much does each fan speed cool?
    "cooling": [stage(f"15 W, fan at {v}%", 60, v, 15) for v in (80, 60, 45, 30)],
}
PROFILE = "profile"          # the fan profile test, see fantune.py
ALL = (*TESTS, PROFILE)
PROFILE_S = 330              # about
ALL_BATTERY = 45             # percent for all of them without the charger
HARMLESS = ("finished", "hot", "background", "load")      # a test may end like this, and the next one still makes sense


def lasts(tests):
    return sum(PROFILE_S if t == PROFILE else sum(s["seconds"] for s in TESTS[t]) for t in tests)


class Lab:
    def __init__(self, load):
        self.load, self.test, self.at = load, None, 0
        self.cooling = False         # a stage was too warm

    @property
    def running(self):
        return self.test is not None

    @property
    def stage(self):
        return TESTS[self.test][self.at] if self.running else None

    @property
    def own(self):
        return self.running and self.stage["own"] and not self.cooling

    @property
    def fan(self):
        return None if not self.running or self.own else 100 if self.cooling else self.stage["fan"]

    @property
    def target(self):
        return self.stage["watts"] if self.running and not self.cooling else None

    def steps(self):
        return [self.fan] * (len(STEP_TEMPS) - 1) + [100]

    def begin(self, test, now, plugged):
        self.test, self.at, self.since, self._seen = test, 0, now, now
        self.plugged, self.cooling, self.rows = bool(plugged), False, []
        self.load.start()

    def look(self, now, s, game=False, fan_lost=False):
        """Once a second. "next" for a new stage, or the reason of the end."""
        past, self._seen = now - self._seen, now
        temp, watts = s.get("control_temp"), s.get("apu_w")
        for why, true in (("slept", past > LONGEST_S), ("charger", bool(s.get("ac_online")) != self.plugged), ("game", game),
                          ("fan", fan_lost), ("unreadable", temp is None or watts is None)):
            if true:
                return self.end(why)
        if temp >= NEVER_C:
            return self.end("hot")
        self.rows = self.rows[-60:] + [(now, temp, watts)]
        lasted = now - self.since
        if self.cooling:
            if temp > COOL_C and lasted < COOL_S:
                return None
            return self._next(now)
        if len(self.rows) >= STOP_S and min(r[1] for r in self.rows[-STOP_S:]) >= RUSH_C:
            self.cooling, self.since, self.load.share = True, now, 0.0
            return "next"
        if self.target:
            steer(self.load, self.rows, False, self.target)
        else:
            self.load.share = 0.0
        return self._next(now) if lasted >= self.stage["seconds"] else None

    def _next(self, now):
        if self.at + 1 >= len(TESTS[self.test]):
            return self.end("finished")
        self.at, self.since, self.cooling = self.at + 1, now, False
        return "next"

    def end(self, reason):
        self.load.stop()
        self.test, self.at, self.cooling = None, 0, False
        return reason

    def left(self, now):
        return max(0, self.stage["seconds"] - (now - self.since)) + sum(s["seconds"] for s in TESTS[self.test][self.at + 1:]) if self.running else 0
