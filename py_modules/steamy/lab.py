"""Only in test versions: short tests that make the handheld do one thing after the other, while
results.py writes down what it does each second.

Together they give the numbers that a pretend handheld needs to behave like this one: what uses power
when nobody plays, how fast the fan turns for each request, how warm each load gets with each fan speed
and how quickly, what the power choices allow, and what the handheld's own fan control would do.

Nothing here can't be undone: a fan speed, one of the app's power choices, and work for the processor or
the graphics. A stage that gets too warm is cut short and cooled down first.
"""

import os
import threading
import time

from .fan import STEP_TEMPS
from .fantune import NEVER_C, RUSH_C, STOP_S, steer

COOL_C, COOL_S = 60, 90      # after a cut the next stage waits until it is this cool, but no longer than this
INDIE_W = (8, 15, 20)        # what Lenovo's quiet mode allows on the original Legion Go: steady, short, peak. Read from a real one
BREAK_C, BREAK_S = 55, 90    # the same between two tests
DEVICE = "device"            # its own fan control
BURST_S, BURST_BEAT_S = 6, 0.05
ENERGY = "/sys/class/powercap/intel-rapl:0/energy_uj"      # the processor counts its own energy. AMD's too, despite the name


def stage(name, seconds, fan=None, watts=None, *, share=None, power="middle", own=False, moving=False, draw=0, closed=False, burst=False, leave=None):
    """`watts`: work until the processor chip uses that much. `share`: always this much work, 0 to 1. `own`: with the
    owner's own fan and power. `moving`, `draw`: what the page shows, something small that turns or something
    heavy. `leave`: how it comes out of the Custom mode, see set_power in power.py. `closed`: without the page. `burst`: also many looks at the power in a few seconds."""
    return {"name": name, "seconds": seconds, "fan": fan, "watts": watts, "share": share, "power": power, "own": own,
            "moving": moving, "draw": draw, "closed": closed, "burst": burst, "leave": leave}


def heat(watts, fans, power="middle"):
    return [stage(f"{watts} W, fan {v}%", 45, v, watts, power=power) for v in fans]


SETTLE = 120                 # seconds, for the one stage that shows where the heat ends up when it has time


TESTS = {
    # Where do the watts come from when nobody plays?
    "rest": [stage("own settings", 25, own=True, burst=True), stage("page stands still", 30, 30, burst=True),
             stage("something moves", 30, 30, moving=True, burst=True), stage("still again", 25, 30),
             stage("still, few watts allowed", 25, 30, power="indie", burst=True)],
    # Does it turn as fast as asked, up and down, and how slow can it go?
    "fan": [stage(f"fan {v}%{way}", s, v) for v, s, way in (
        (40, 20, ""), (20, 20, ""), (15, 18, ""), (10, 18, ""), (15, 15, " again"), (20, 15, " up"), (30, 18, ""), (50, 18, ""), (60, 15, ""), (70, 15, ""),
        (80, 15, ""), (100, 20, ""), (60, 20, " down"), (30, 20, " down"), (20, 20, " down"))],
    # How warm does which load get with which fan? First the fast one, so that it only gets warmer.
    # With 8 W only that much is allowed, too: where something else uses more by itself, there would be no such stage.
    "heat": [*heat(8, (50, 20), "indie"), *heat(15, (80,)), stage("15 W, fan 50%, long", SETTLE, 50, 15), *heat(15, (30,)), stage("then no load, 30%", 50, 30), *heat(22, (100, 70, 50), "aaa"),
             stage("then no load, 100%", 40, 100)],
    # How steady is it, and how many watts come from how much work?
    "load": [stage(f"work {round(s * 100)}%", 15, 70, share=s, burst=True) for s in (0.1, 0.2, 0.35, 0.5, 0.75)]
            + [stage(f"{w} W steady", 30, 60, w, burst=True) for w in (9, 12, 18)],
    # The same, but the graphics do it.
    "graphics": [stage("light drawing", 30, 60, draw=1, burst=True), stage("heavy drawing", 40, 60, draw=2, burst=True),
                 stage("heavy and work", 30, 80, share=0.5, draw=2)],
    # What do the power choices really allow?
    "power": [stage(f"all work, {name}", 30, 90, share=1.0, power=choice) for choice, name in (("indie", "Indie"), ("middle", "middle"), ("aaa", "AAA"))],
    # Does Indie hold its few watts when it comes after the most power? And which way out of Custom makes it so?
    "limits": [s for way in (None, "wait", "around", "direct", "first") for s in (
        stage(f"most power before {way or 'now'}", 12, 100, share=1.0, power="full"),
        stage(f"Indie, {way or 'now'}", 25, 100, share=1.0, power="indie", leave=way))],
    # What would the handheld do by itself?
    "device": [stage("own fan, no load", 25, DEVICE), stage("own fan, 12 W", 45, DEVICE, 12), stage("own fan, 18 W", 45, DEVICE, 18)],
    # Does our own page use power?
    "closed": [stage("page closed", 40, 30, closed=True, burst=True)],
}
# For a handheld whose fan this app does not steer: it only watches what the handheld does by itself.
WATCHED_HEAT = [stage("no load", 20), *(stage(f"{w} W", s, None, w) for w, s in ((8, 60), (12, 60), (15, 90))), stage("then no load", 60),
                stage("20 W", 60, None, 20, power="aaa"), stage("and no load", 45)]
PROFILE = "profile"          # the fan profile test, see fantune.py
PROFILE_S = 330              # about
ALL = ("rest", PROFILE, "heat", "fan", "graphics", "load", "device", "power", "closed")      # the most important ones first
ORDER = (*ALL, "limits")
BUTTONS = {"all": ALL, "short": ("limits", "rest", "graphics"), "rest": ("rest", "closed"), "fan": ("fan", "device"), "heat": ("heat", "load", "power"), "graphics": ("graphics",),
           PROFILE: (PROFILE,)}
NO_WATTS = 25.0              # where no sensor tells the watts, all work counts as this many
ALL_BATTERY = 40             # percent for all of them without the charger
TRIES = 2                    # for a test that the charger, or a warm handheld, got in the way of
AGAIN = ("charger", "not_ready", "error", "stalled")
BLIND_S = 5                  # so long the temperature may be missing: the fan is at full speed meanwhile
FAN_TRIES = 3                # so often a stage is given up because the fan did not follow, before the test is
STOPS = ("cancelled", "game", "slept", "changed", "interrupted")      # somebody wants the handheld. Anything else: on to the next one


# What somebody is asked before the start, because it changes the numbers. The room in °F.
ROOM_F = (40, 110)
QUESTIONS = {"place": ("upright", "hands", "flat"), "fan": ("clean", "dusty", "unknown"), "cover": ("none", "case")}


def answers(given):
    """Only what was asked, or None."""
    if not isinstance(given, dict) or any(given.get(q) not in choices for q, choices in QUESTIONS.items()):
        return None
    room = given.get("room_f")
    if type(room) is not int or not ROOM_F[0] <= room <= ROOM_F[1]:
        return None
    # `cleaned`: since the test before this one. Only asked when there is one, see cleaned.py.
    more = {"cleaned": given["cleaned"]} if isinstance(given.get("cleaned"), bool) else {}
    return {"room_f": room, **{q: given[q] for q in QUESTIONS}, **more}


def tests_for(fan, power):
    """The tests that this handheld can take. `fan`: this app can set any speed there. `power`: it has power
    choices. Where it has neither, nothing at all is changed: there is only work, and a look at what happens."""
    if fan:
        return TESTS
    chosen = {**{t: TESTS[t] for t in ("rest", "graphics", "load", "power", "closed")}, "heat": WATCHED_HEAT}
    return {t: [{**s, "fan": DEVICE, "power": s["power"] if power else None} for s in stages] for t, stages in chosen.items() if power or t != "power"}


def order(tests, fan):
    return [t for t in ORDER if t in tests or fan and t == PROFILE]


def lasts(names, tests):
    return sum(PROFILE_S if t == PROFILE else sum(s["seconds"] for s in tests[t]) for t in names)


class Lab:
    def __init__(self, load):
        self.load, self.test, self.at, self.tests = load, None, 0, TESTS
        self.cooling = False         # a stage was too warm

    @property
    def running(self):
        return self.test is not None

    @property
    def stage(self):
        return self.tests[self.test][self.at] if self.running else None

    @property
    def own(self):
        return self.running and self.stage["own"] and not self.cooling

    @property
    def fan(self):
        return None if not self.running or self.own else 100 if self.cooling else self.stage["fan"]

    @property
    def target(self):
        return self.stage["watts"] if self.running and not self.cooling else None

    @property
    def part(self):
        return None if not self.running else "cooling down" if self.cooling else self.stage["name"]

    def shows(self, what):
        return self.running and not self.cooling and self.stage[what]

    def steps(self):
        return [self.fan] * (len(STEP_TEMPS) - 1) + [100]

    def begin(self, test, now, plugged):
        self.test, self.at, self.since, self._seen = test, 0, now, now
        self.plugged, self.cooling, self.rows = bool(plugged), False, []
        self._blind, self._lost = None, 0
        self.load.start()

    def look(self, now, s, game=False, fan_lost=False):
        """Once a second. "next" for a new stage, or the reason of the end. A look that comes late is no
        reason to stop: whether it slept is known from another clock."""
        self._seen = now
        temp, watts = s.get("control_temp"), s.get("apu_w")
        for why, true in (("charger", bool(s.get("ac_online")) != self.plugged), ("game", game)):
            if true:
                return self.end(why)
        if temp is None:
            self.load.share = 0.0
            self._blind = self._blind or now
            return self.end("unreadable") if now - self._blind >= BLIND_S else None
        self._blind = None
        if fan_lost:             # the other speeds may still work
            self._lost += 1
            return self.end("fan") if self._lost >= FAN_TRIES else self._next(now)
        if temp >= NEVER_C:
            return self.end("hot")
        self.rows = self.rows[-60:] + [(now, temp, watts or 0)]
        lasted = now - self.since
        if self.cooling:
            if temp > COOL_C and lasted < COOL_S:
                return None
            return self._next(now)
        if len(self.rows) >= STOP_S and min(r[1] for r in self.rows[-STOP_S:]) >= RUSH_C:
            self.cooling, self.since, self.load.share = True, now, 0.0
            return "next"
        if self.target and watts is None:
            self.load.share = min(1.0, self.target / NO_WATTS)
        elif self.target:
            steer(self.load, self.rows, False, self.target)
        else:
            self.load.share = self.stage["share"] or 0.0
        return self._next(now) if lasted >= self.stage["seconds"] else None

    def _next(self, now):
        if self.at + 1 >= len(self.tests[self.test]):
            return self.end("finished")
        self.at, self.since, self.cooling = self.at + 1, now, False
        return "next"

    def end(self, reason):
        self.load.stop()
        self.test, self.at, self.cooling = None, 0, False
        return reason

    def left(self, now):
        return max(0, self.stage["seconds"] - (now - self.since)) + sum(s["seconds"] for s in self.tests[self.test][self.at + 1:]) if self.running else 0


class Burst:
    """Many looks at the power within a few seconds: does it really jump, or only from one second to the next?"""

    def __init__(self, sys_):
        gpu = sys_.hwmon("amdgpu")
        self.s, self.found, self._on = sys_, [], False
        self.files = [f for f in (f"{gpu}/power1_input", f"{gpu}/power1_average", ENERGY) if sys_.exists(f)]

    def begin(self, test, part):
        if self.files and not self._on:
            self._on = True
            threading.Thread(target=self._go, args=(test, part), daemon=True).start()

    def _go(self, test, part):
        try:
            began, rows = time.monotonic(), []
            while (at := time.monotonic() - began) < BURST_S:
                rows.append((round(at * 1000), *(self.s.int(f) for f in self.files)))
                time.sleep(BURST_BEAT_S)
            self.found.append({"test": test, "part": part, "files": self.files, "rows": rows})
        finally:
            self._on = False


def graphics_time(sys_):
    """{program: nanoseconds the graphics chip has worked for it}, by the kernel's own count. It reads some
    thousand small files, so only now and then, and not in the loop that steers the fan."""
    found, seen = {}, set()
    for path in sys_.glob("/proc/[0-9]*/fdinfo/*"):
        text = sys_.read(path) or ""
        if "drm-engine-gfx" not in text:
            continue
        lines = dict(line.split(":", 1) for line in text.splitlines() if ":" in line)
        who = lines.get("drm-pdev"), lines.get("drm-client-id")
        used = (lines.get("drm-engine-gfx") or "").split()
        if who in seen or not used or not used[0].isdigit():
            continue
        seen.add(who)
        name = (sys_.read(f"/proc/{path.split('/')[2]}/comm") or "?").strip()
        found[name] = found.get(name, 0) + int(used[0])
    return found


SUPPLY = ("type", "status", "online", "present", "health", "technology", "cycle_count", "capacity_level", "usb_type", "charge_type*", "charge_control_*",
          "charge_behaviour", "voltage_*", "current_*", "power_*", "energy_*", "charge_full*", "charge_now", "temp*", "time_to_*", "alarm")
STREAMING = (".local/share/Steam/ubuntu12_32/streaming_client", ".local/share/Steam/ubuntu12_64/streaming_client",
             ".local/share/Steam/steamrt64/streaming_client")


def details(sys_, home):
    """What other parts of this app will want to know about this handheld, and cannot ask for later. No serial number."""
    supplies = {f"{d.rsplit('/', 1)[1]}/{f.rsplit('/', 1)[1]}": sys_.read(f) for d in sys_.glob("/sys/class/power_supply/*")
                if sys_.read(f"{d}/scope") != "Device" for p in SUPPLY for f in sys_.glob(f"{d}/{p}")}
    return {"power supplies": supplies, "lights": sorted(f.rsplit("/", 1)[1] for f in sys_.glob("/sys/class/leds/*") if "input" not in f),
            "Steam's streaming program": [f for f in STREAMING if sys_.exists(os.path.join(home, f))],
            "kernel": sys_.read("/proc/sys/kernel/osrelease"), "screen timing": sys_.read("/sys/class/drm/card0-eDP-1/modes") or sys_.read("/sys/class/drm/card1-eDP-1/modes")}


class Everything:
    """All numbers that this handheld's own drivers give, every few seconds. Names and values only."""
    FILES = ("/sys/class/backlight/*/actual_brightness", "/sys/devices/system/cpu/cpu0/cpuidle/state*/time",
             "/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq", "/sys/class/drm/card*/device/gpu_busy_percent",
             "/sys/class/drm/card*/device/mem_info_gtt_used", "/sys/class/drm/card*/device/mem_info_vram_used",
             "/sys/class/firmware-attributes/*/attributes/ppt_*/current_value", "/sys/class/thermal/thermal_zone*/temp",
             "/sys/class/power_supply/BAT*/voltage_now", "/sys/class/power_supply/BAT*/power_now", "/sys/class/power_supply/BAT*/energy_now",
             "/proc/loadavg", "/sys/firmware/acpi/platform_profile")
    HWMON = ("temp*_input", "fan*_input", "power*_input", "power*_average", "in*_input", "freq*_input", "curr*_input")

    def __init__(self, sys_, clean):
        self.s, self.clean, self.files = sys_, clean, None

    def look(self):
        """[(name, value)]"""
        if self.files is None:
            self.files = [(f, f) for pattern in self.FILES for f in sorted(self.s.glob(pattern))]
            for folder in sorted(self.s.glob("/sys/class/hwmon/hwmon*")):
                name = self.clean(self.s.read(f"{folder}/name"))
                if name != "other":
                    self.files += [(f"{name}/{f.rsplit('/', 1)[1]}", f) for p in self.HWMON for f in sorted(self.s.glob(f"{folder}/{p}"))]
        return [(name, self.s.read(f)) for name, f in self.files]


def summary(rows, columns):
    """[(test, part, W, °C, RPM, battery W)] of the last seconds of each part: short enough for a photo."""
    at = {c: i for i, c in enumerate(columns)}
    groups = []
    for r in rows:
        key = r[at["test"]], r[at["part"]]
        if key[1] is None:
            continue
        if not groups or groups[-1][0] != key:
            groups.append((key, []))
        groups[-1][1].append(r)

    def mean(group, names, digits):
        known = [max(v) for r in group[-8:] if (v := [r[at[n]] for n in names if r[at[n]] is not None])]
        return round(sum(known) / len(known), digits) if known else None
    return [(*key, mean(g, ["apu_w"], 1), mean(g, ["cpu_c", "gpu_c"], 0), mean(g, ["rpm"], 0), mean(g, ["battery_w"], 1)) for key, g in groups if key[1] != "cooling down"]
