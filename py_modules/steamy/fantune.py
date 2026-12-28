"""Makes fan speeds for this one handheld, in the place where it is used.

How much air it takes to stay cool depends on the room, the hands around it, the dust inside and
the fan itself, so nobody can know it beforehand. This finds out. It begins with no extra work and
the slowest fan, and then adds work in steps. In each step the fan only gets faster when it would
become warmer than that step may be. Those pairs of temperature and speed are the new fan speeds:
the slowest fan that was enough, for each amount of work.

It is only worth something when the steps really differ. On the first real handheld all four ran at
16 to 18 W, because something kept it busy from the start. With the same work a slower fan is just
warmer, so the result was upside down. So it has to be quiet first, the other steps are spread
between that and the last one, and without a clear difference there is no result.

More work than the last step was never measured. From there on the speed rises steeply, so
that a big game with full power gets more air than it probably needs, and not less.
"""

import math
import time

from .fan import RPM_PER_LEVEL, STEP_TEMPS, sanitize_steps

TUNED = "tuned"              # its name as a fan choice
MODELS = ("go1",)            # nobody has tried it anywhere yet, so first where the fan is known best
CHOICE = "aaa"               # 20 W: the most the processor may take while it runs
# (name, the warmest it should get). Lenovo's chip speeds the fan up by itself from about 80.
PARTS = (("rest", 60), ("light", 64), ("medium", 69), ("heavy", 73))
QUIET_W, HEAVY_W = 11, 18    # used by the processor chip: at most this without our work, and in the last part
OFF_W = 0.2                  # of the watts a part should have
WAY = 2                      # how it was measured. Results from before were wrong, see above
APART = 2                    # degrees between two parts in the result, or a warmer one would count for a cooler one
LEAST_FAN = 20               # percent. About 1,500 RPM, the slowest that was measured to be kept
FLOOR = (20, 20, 20, 30, 80, 100)      # percent for each of STEP_TEMPS, whatever was measured
STEEP = 2.5                  # percent for each degree above the hottest thing that was measured
LEAST_S, MOST_S = 50, 120    # for one part
WAIT_S, WINDOW_S = 12, 20    # after a change of the fan before the next one, and what is looked at
HURRY_S = 6                  # instead, when it is too warm already
AHEAD_S, MOST_AHEAD = 20, 6  # it is steered by where the temperature will be then, but by no more degrees than this
TURNS = 2                    # so often it may change its mind in one part, or it could go on forever
ABOVE, BELOW = 1, 4          # degrees from the limit that are left alone
STILL = 1.2                  # degrees between the two halves of the window: it has settled
RUSH_C, STOP_C, STOP_S, NEVER_C = 78, 82, 3, 88      # full fan; too hot, this long; too hot at once
RUSH_S = 8                   # the fan had this long to help
CALMED = 15                  # percent more than before the rush, once it is over
OFF, FAR_OFF = 8, 15         # percent. The real speed may be this much slower, or this much faster, than asked
ALONE_C = 65                 # Lenovo's chip may want a faster fan above this, never below
# The load: quickly to its watts, then hardly any change, or it would follow every jump of the sensor.
# (how fast it is changed, seconds of watts that count for that)
FIND, HOLD = (1.5, 4), (0.4, 10)
FOUND_W = 1.5                # so near to the watts it should have, it is held
SHOW_S = 10                  # seconds of watts in the number people see
WARM_C, LEAST_BATTERY = 60, 20
BEFORE_S = 15                # before it starts it has to be quiet for so long, on average
LONGEST_S = 5                # between two looks. More than that: it slept, or stood still


def mean(values):
    return sum(values) / len(values)


def slope(rows):
    """Degrees per second, over all of them."""
    at, warm = mean([r[0] for r in rows]), mean([r[1] for r in rows])
    spread = sum((r[0] - at) ** 2 for r in rows)
    return sum((r[0] - at) * (r[1] - warm) for r in rows) / spread if spread else 0


def watts_of(rows, seconds):
    """The number jumps from second to second, also under steady work."""
    return mean([r[2] for r in rows[-seconds:]])


def steer(load, rows, hot, target):
    pace, seconds = HOLD if abs(watts_of(rows, HOLD[1]) - target) <= FOUND_W else FIND
    load.steer(watts_of(rows, seconds), hot, target, pace=pace)


def ready(s, game, watts):
    """{what has to be right before it starts: whether it is}, in the order of the checklist. `watts`:
    what the processor chip used on average in the last seconds."""
    percent, temp = s.get("battery_pct"), s.get("control_temp")
    return {"battery": bool(s.get("ac_online")) or percent is not None and percent >= LEAST_BATTERY,
            "game": not game, "quiet": watts is not None and watts <= QUIET_W, "cool": temp is not None and temp < WARM_C}


def speeds(points):
    """The fan speed for each of STEP_TEMPS, from what was measured."""
    known = []
    for p in points:             # in the order of the work, so more work never means less fan
        known.append((max(p["temp"], known[-1][0] + APART), max(p["fan"], known[-1][1])) if known else (p["temp"], p["fan"]))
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
        if raw.get("way") != WAY or len(points) < 2 or len(raw["steps"]) != len(STEP_TEMPS):
            return None
        return {"way": WAY, "steps": steps, "points": points, "hot": raw.get("hot") is True, "at": int(raw["at"])}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


class FanTune:
    """`part`: the place in PARTS, or None."""

    def __init__(self, load):
        self.load, self.part, self.last = load, None, None      # `last`: how the newest one ended
        self.points, self.fan, self.result, self.rows = [], LEAST_FAN, None, []

    @property
    def running(self):
        return self.part is not None

    def steps(self):
        """The same speed at any temperature that is still fine."""
        return [self.fan] * (len(STEP_TEMPS) - 1) + [100]

    def begin(self, now, plugged):
        self.plugged, self.last, self.result = bool(plugged), None, None
        self.points, self.fan, self.rows = [], LEAST_FAN, []
        self._hot_since = None
        self._next(0, now)
        self.load.start()

    def _next(self, part, now):
        self.part, self.since, self._seen, self._changed, self._raised = part, now, now, now, None
        self._turns, self._rushed = 0, None
        # More work never needs less fan. So the speed that was enough before is where it starts, and the least.
        self._least = self.fan = max(LEAST_FAN, min(100, math.ceil(self.points[-1]["fan"] / 5) * 5)) if self.points else LEAST_FAN
        rest = self.points[0]["watts"] if self.points else None
        self.target = None if rest is None else rest + (HEAVY_W - rest) * part / (len(PARTS) - 1)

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
            self._rushed = self.fan
            self._turn(100, now)
        self._hot_since = (self._hot_since or now) if self.fan == 100 and lately >= STOP_C else None
        if self._hot_since is not None and now - self._hot_since >= RUSH_S:
            return self._too_hot(now, lately)
        if self.target:
            steer(self.load, self.rows, temp >= STOP_C, self.target)
        return self._steer(now, PARTS[self.part][1])

    def _turn(self, fan, now):
        up = fan > self.fan
        self._turns += self._raised is not None and self._raised != up
        self.fan, self._changed, self._raised = fan, now, up

    def _wrong_watts(self, watts):
        """Why this part has not the work it should have, or None."""
        if self.target is None:
            return "background" if watts > QUIET_W else None
        if abs(watts - self.target) <= self.target * OFF_W and watts - self.points[-1]["watts"] >= (HEAVY_W - QUIET_W) / len(PARTS):
            return None
        return "background" if watts > self.target else "load"

    def _steer(self, now, goal):
        lasted, since = now - self.since, now - self._changed
        if lasted >= MOST_S:
            return self._done(now)
        if since < (HURRY_S if min(r[1] for r in self.rows[-STOP_S:]) > goal + ABOVE else WAIT_S):
            return None
        rows = [r for r in self.rows if r[0] > self._changed]
        if self._rushed is not None and rows[-1][1] < goal:      # full speed was for safety, not what it takes
            fan, self._rushed = min(100, self._rushed + CALMED), None
            self.fan, self._changed, self._raised = fan, now, None
            return None
        ahead = mean([r[1] for r in rows]) + max(-MOST_AHEAD, min(MOST_AHEAD, slope(rows) * (AHEAD_S + (now - rows[0][0]) / 2)))
        off = ahead - goal
        if off > ABOVE and self.fan < 100:
            self._turn(min(100, self.fan + self._much(off)), now)
        elif off < -BELOW and self.fan > self._least and self._turns < TURNS:
            self._turn(max(self._least, self.fan - self._much(-off)), now)
        elif lasted >= LEAST_S and since >= WINDOW_S and len(rows) >= WINDOW_S - LONGEST_S:
            half = len(rows) // 2
            still = abs(mean([r[1] for r in rows[half:]]) - mean([r[1] for r in rows[:half]])) <= STILL
            if still and self._wrong_watts(mean([r[2] for r in rows])) is None:
                return self._done(now)
        return None

    def _much(self, off):
        """Smaller steps once it went too far."""
        return max(5, min(20 // (1 + self._turns), round(off * 2 / 5) * 5))

    def _done(self, now):
        """This part is known. Where it is still rising, what it is heading for counts."""
        rows = [r for r in self.rows if r[0] > self._changed] or self.rows
        wrong = self._wrong_watts(watts_of(self.rows, WINDOW_S))
        if wrong == "load" and self.fan == 100:      # it got less work because it was too hot
            return self._too_hot(now, max(r[1] for r in rows))
        if wrong:
            return self.end(wrong)
        real = self._real(rows[-10:])
        if real is not None and (real < self.fan - OFF or real > self.fan + FAR_OFF and max(r[1] for r in rows) < ALONE_C):
            return self.end("fan")
        rises = max(0, min(MOST_AHEAD, slope(rows) * AHEAD_S)) if len(rows) >= WAIT_S else 0
        self._keep(mean([r[1] for r in rows[-10:]]) + rises, rows)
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
        self._keep(temp, self.rows)
        self.points[-1]["fan"] = 100
        return self._finish(True)

    def _finish(self, hot):
        self.result = {"way": WAY, "steps": speeds(self.points), "points": self.points, "hot": hot, "at": round(time.time())}
        return self.end("finished")

    def end(self, reason):
        self.load.stop()
        self.part, self.last = None, reason
        return reason

    def view(self, now):
        out = {"part": None, "last": self.last, "points": self.points if self.running else [], "done": 0, "fan": None, "goal": None, "watts": None}
        if self.running:
            name, goal = PARTS[self.part]
            out.update(part=name, fan=self.fan, goal=goal, watts=round(watts_of(self.rows, SHOW_S), 1) if self.rows else None,
                       done=round((self.part + min(1, (now - self.since) / MOST_S)) / len(PARTS), 2))
        return out
