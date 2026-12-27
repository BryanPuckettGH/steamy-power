"""Makes fan speeds for this one handheld, in the place where it is used.

How much air it takes to stay cool depends on the room, the hands around it, the dust inside and
the fan itself, so nobody can know it beforehand. This finds out. It begins with no extra work and
then adds some in steps. In each step it turns the fan up or down until the temperature stays near
a goal, and writes down how fast the fan had to be. Those pairs of temperature and speed are the
new fan speeds: the slowest fan that was enough, for each amount of work.

More work than the last step was never measured. From there on the speed rises steeply, so
that a big game with full power gets more air than it probably needs, and not less.
"""

import math
import time

from .fan import RPM_PER_LEVEL, STEP_TEMPS, sanitize_steps

TUNED = "tuned"              # its name as a fan choice
MODELS = ("go1",)            # nobody has tried it anywhere yet, so first where the fan is known best
CHOICE = "aaa"               # 20 W: the most the processor may take while it runs
# (name, watts used by the processor chip, the temperature to hold). More work may be warmer: a fan
# that fights for every degree is loud. Lenovo's chip speeds the fan up by itself from about 80.
PARTS = (("rest", 0, 50), ("light", 8, 58), ("medium", 13, 66), ("heavy", 18, 72))
LEAST_FAN, FIRST_FAN = 20, 30     # percent. About 1,500 RPM, the slowest that was measured to be kept
HEAD_START = 10              # percent more fan when the work gets a lot more
FLOOR = (20, 20, 20, 30, 80, 100)      # percent for each of STEP_TEMPS, whatever was measured
STEEP = 2.5                  # percent for each degree above the hottest thing that was measured
LEAST_S, MOST_S = 50, 120    # for one part
WAIT_S, WINDOW_S = 12, 20    # after a change of the fan before the next one, and what is looked at
AHEAD_S, MOST_AHEAD = 20, 6  # it is steered by where the temperature will be then, but by no more degrees than this
TURNS = 2                    # so often it may change its mind in one part, or it could go on forever
ABOVE, BELOW = 2, 4          # degrees from the goal that are left alone
STILL = 1.2                  # degrees between the two halves of the window: it has settled
RUSH_C, STOP_C, STOP_S, NEVER_C = 78, 82, 3, 88      # full fan; too hot, this long; too hot at once
RUSH_S = 8                   # the fan had this long to help
OFF = 8                      # percent. A real speed that is further from the asked one was not our doing
ALONE_C = 65                 # Lenovo's chip may want a faster fan above this, never below
LEAST_W = 11                 # with less work than that at the end it says too little
WARM_C, LEAST_BATTERY = 60, 20
LONGEST_S = 5                # between two looks. More than that: it slept, or stood still


def mean(values):
    return sum(values) / len(values)


def slope(rows):
    """Degrees per second, over all of them."""
    at, warm = mean([r[0] for r in rows]), mean([r[1] for r in rows])
    spread = sum((r[0] - at) ** 2 for r in rows)
    return sum((r[0] - at) * (r[1] - warm) for r in rows) / spread if spread else 0


def ready(s, game):
    """{what has to be right before it starts: whether it is}, in the order of the checklist."""
    percent, temp = s.get("battery_pct"), s.get("control_temp")
    return {"battery": bool(s.get("ac_online")) or percent is not None and percent >= LEAST_BATTERY,
            "game": not game, "cool": temp is not None and temp < WARM_C}


def speeds(points):
    """The fan speed for each of STEP_TEMPS, from what was measured."""
    best = {}
    for p in sorted(points, key=lambda p: p["temp"]):
        best[p["temp"]] = max(p["fan"], *best.values(), 0) if best else p["fan"]      # hotter is never slower
    known = list(best.items())
    out = []
    for t, least in zip(STEP_TEMPS, FLOOR):
        (first, v), (last, most) = known[0], known[-1]
        if t > last:
            v = most + (t - last) * STEEP
        elif t > first:
            (t0, v0), (t1, v1) = next((a, b) for a, b in zip(known, known[1:]) if t <= b[0])
            v = v0 + (v1 - v0) * (t - t0) / (t1 - t0)
        out.append(max(least, math.ceil(round(v, 1) / 5) * 5))
    return sanitize_steps(out)


def clean(raw):
    """A saved result, or None when it is not one."""
    try:
        points = [{k: round(float(p[k]), 1) for k in ("watts", "temp", "fan")} for p in raw["points"]][:len(PARTS)]
        steps = [max(a, b) for a, b in zip(sanitize_steps(raw["steps"]), FLOOR)]
        if len(points) < 2 or len(raw["steps"]) != len(STEP_TEMPS):
            return None
        return {"steps": steps, "points": points, "hot": raw.get("hot") is True, "at": int(raw["at"])}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


class FanTune:
    """`part`: the place in PARTS, or None."""

    def __init__(self, load):
        self.load, self.part, self.last = load, None, None      # `last`: how the newest one ended
        self.points, self.fan, self.result = [], FIRST_FAN, None

    @property
    def running(self):
        return self.part is not None

    def steps(self):
        """The same speed at any temperature that is still fine."""
        return [self.fan] * (len(STEP_TEMPS) - 1) + [100]

    def begin(self, now, plugged):
        self.plugged, self.last, self.result = bool(plugged), None, None
        self.points, self.fan, self.rows = [], FIRST_FAN, []
        self._hot_since = None
        self._next(0, now)
        self.load.start()

    def _next(self, part, now):
        self.part, self.since, self._seen, self._changed, self._raised = part, now, now, now, None
        self._turns = 0
        if PARTS[part][0] in ("medium", "heavy"):
            self.fan = min(100, self.fan + HEAD_START)

    def look(self, now, s, rpm=None, game=False, fan_lost=False):
        """Once a second. Returns the name of a part that begins, or the reason of the end."""
        if not self.running:
            return None
        past, self._seen = now - self._seen, now
        temp, watts = s.get("control_temp"), s.get("apu_w")
        for why, true in (("slept", past > LONGEST_S), ("charger", bool(s.get("ac_online")) != self.plugged), ("game", game),
                          ("fan", fan_lost), ("unreadable", temp is None or watts is None)):
            if true:
                return self.end(why)
        self.rows = [r for r in self.rows if now - r[0] < WINDOW_S] + [(now, temp, watts, rpm)]
        lately = min(r[1] for r in self.rows[-STOP_S:])
        if temp >= NEVER_C:
            return self._too_hot(now, temp)
        if len(self.rows) >= STOP_S and lately >= RUSH_C and self.fan < 100:
            self._turn(100, now)
        self._hot_since = (self._hot_since or now) if self.fan == 100 and lately >= STOP_C else None
        if self._hot_since is not None and now - self._hot_since >= RUSH_S:
            return self._too_hot(now, lately)
        _, target, goal = PARTS[self.part]
        if target:
            self.load.steer(watts, temp >= STOP_C, target, pace=3)
        return self._steer(now, goal, target)

    def _turn(self, fan, now):
        up = fan > self.fan
        self._turns += self._raised is not None and self._raised != up
        self.fan, self._changed, self._raised = fan, now, up

    def _steer(self, now, goal, target):
        lasted, since = now - self.since, now - self._changed
        if lasted >= MOST_S:
            return self._done(now)
        if since < WAIT_S:
            return None
        rows = [r for r in self.rows if r[0] > self._changed]
        ahead = mean([r[1] for r in rows]) + max(-MOST_AHEAD, min(MOST_AHEAD, slope(rows) * (AHEAD_S + (now - rows[0][0]) / 2)))
        off = ahead - goal
        if off > ABOVE and self.fan < 100:
            self._turn(min(100, self.fan + self._much(off)), now)
        elif off < -BELOW and self.fan > LEAST_FAN and self._turns < TURNS:
            self._turn(max(LEAST_FAN, self.fan - self._much(-off)), now)
        elif lasted >= LEAST_S and since >= WINDOW_S and len(rows) >= WINDOW_S - LONGEST_S:
            half = len(rows) // 2
            still = abs(mean([r[1] for r in rows[half:]]) - mean([r[1] for r in rows[:half]])) <= STILL
            works = not target or abs(mean([r[2] for r in rows]) - target) <= target * 0.15
            if still and works:
                return self._done(now)
        return None

    def _much(self, off):
        """Smaller steps once it went too far."""
        return max(5, min(20 // (1 + self._turns), round(off * 2 / 5) * 5))

    def _done(self, now):
        """This part is known. Where it is still rising, what it is heading for counts."""
        rows = [r for r in self.rows if r[0] > self._changed] or self.rows
        real = self._real(rows[-10:])
        if real is not None and (real < self.fan - OFF or real > self.fan + OFF and max(r[1] for r in rows) < ALONE_C):
            return self.end("fan")
        rises = max(0, min(MOST_AHEAD, slope(rows) * AHEAD_S)) if len(rows) >= WAIT_S else 0
        self._keep(mean([r[1] for r in rows[-10:]]) + rises, rows[-10:])
        if self.part + 1 < len(PARTS):
            self._next(self.part + 1, now)
            return PARTS[self.part][0]
        return self._finish(False)

    @staticmethod
    def _real(rows):
        """How fast it turns, in percent."""
        turned = [r[3] for r in rows if r[3] is not None]
        return mean(turned) / RPM_PER_LEVEL if turned else None

    def _keep(self, temp, rows):
        # Lenovo's chip may have turned it faster than asked. Then that is the speed it took.
        real = self._real(rows) or 0
        fan = min(100, real) if real > self.fan + OFF else self.fan
        self.points.append({"watts": round(mean([r[2] for r in rows]), 1), "temp": round(temp, 1), "fan": round(fan)})

    def _too_hot(self, now, temp):
        """Even the fastest fan is not enough for this much work. What is known so far still counts."""
        if self.part < 2:
            return self.end("hot")
        self.fan = 100
        self._keep(temp, self.rows[-STOP_S:])
        self.points[-1]["fan"] = 100
        return self._finish(True)

    def _finish(self, hot):
        if max(p["watts"] for p in self.points) < LEAST_W:
            return self.end("load")
        self.result = {"steps": speeds(self.points), "points": self.points, "hot": hot, "at": round(time.time())}
        return self.end("finished")

    def end(self, reason):
        self.load.stop()
        self.part, self.last = None, reason
        return reason

    def view(self, now):
        out = {"part": None, "last": self.last, "points": self.points if self.running else [], "done": 0, "fan": None, "goal": None}
        if self.running:
            name, _, goal = PARTS[self.part]
            out.update(part=name, fan=self.fan, goal=goal,
                       done=round((self.part + min(1, (now - self.since) / MOST_S)) / len(PARTS), 2))
        return out
