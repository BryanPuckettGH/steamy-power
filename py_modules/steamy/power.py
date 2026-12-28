"""TDP, GPU, CPU and charge limit.

Each part is off until the user turns it on, remembers what was there before its
first write, and puts it back when it is turned off. How the watts are set differs
per handheld, see handhelds.py. The limits are read from the device every time: on
some they change with the charger.

TDP, GPU and CPU writes derived from Legion of Fans, Copyright (c) 2026
marcodifatta, which mirrors SimpleDeckyTDP, Copyright (c) 2023 Aarron Lee. Both
BSD-3-Clause.
"""

import json
import os
import threading
import time
from contextlib import contextmanager

from . import hw
from .handhelds import CUSTOM, HIGH, KNOWN, LOW, MIDDLE

ATTRIBUTES = "/sys/class/firmware-attributes"
STEADY, SHORT, PEAK = RAILS = ("ppt_pl1_spl", "ppt_pl2_sppt", "ppt_pl3_fppt")
CAPS = {STEADY: "power1_cap", PEAK: "power2_cap"}    # the graphics driver's names for them
GPU_MODES = ("BATTERY", "BALANCE", "MAX", "RANGE")
GPU_LEVEL = {"BATTERY": "low", "BALANCE": "auto", "MAX": "high", "RANGE": "manual"}
CPU_MODES = ("battery", "auto", "max", "manual")
CPU_VALUES = {
    "battery": {"cpuBoost": False, "powerGovernor": "powersave", "epp": "power"},
    "max": {"cpuBoost": True, "powerGovernor": "performance", "epp": "performance"},
}
CPU = "/sys/devices/system/cpu"
SMT = f"{CPU}/smt/control"
BOOST = f"{CPU}/cpufreq/boost"
BOOSTS = f"{CPU}/cpufreq/policy*/boost"     # and one for each core
CHARGE_TO = 80      # percent, where the device takes a number
GONE_S = 20         # after this long without an answer, the watts files count as missing
UNREADABLE = "cannot be read"
PARTS = ("tdp", "gpu", "cpu")
# The choices on the main screen, and the fan speed that goes with each. The order is
# also the order in which the Legion button + Y steps through. "full" and "own" have no
# mode of their own.
POWER = {"indie": "quiet", "middle": "balanced", "aaa": "loud", "full": "loud", "own": None}


def nearest(watts):
    """The ready-made choice closest to someone's own watts."""
    return "indie" if watts <= 11 else "middle" if watts <= 17 else "aaa" if watts <= 25 else "full"


def fan_for(choice, own_watts):
    """The fan speed that matches a power choice."""
    return POWER[nearest(own_watts) if choice == "own" else choice]


class Power:
    def __init__(self, sys_, state_path, log=None, delay=0.3, hand=KNOWN["go1"]):
        self.s = sys_
        self.h = hand
        self.log = log or (lambda msg: None)
        self.delay = delay
        self.closed = False
        self.rival = False      # another app that sets the power is on
        self.lock = threading.RLock()
        self.path = state_path   # originals, kept on disk so a crash cannot lose them
        self.originals = self._load()
        self.mode_we_set = None      # last mode this plugin wrote, to tell who changed it
        self.asked = None            # the steady watts this plugin wrote last
        self.busy = False            # in the middle of a change: the mode may be a step on the way
        self.mode_writes = 0         # on some devices each one also switches the fan curves off
        self.main_loop = None        # the thread that must never wait for a slow file
        self.last = {}               # and gets the last answer instead: path -> text
        self.looked = False
        self.answered = False        # the watts files did at least once,
        self.gone_at = None          # and since when they no longer do

    # ------------------------------------------------------------ files that can take seconds

    def _slow(self, path):
        """The watts and the charge limit: owners of a Legion Go S waited up to 12 seconds
        for one of them, and the whole panel with it."""
        if threading.get_ident() != self.main_loop:
            self.last[path] = self.s.read(path)
        return self.last.get(path)

    def _put(self, path, value):
        ok = self.s.write(path, value)
        if ok:
            self.last[path] = str(value)      # until the next look
        return ok

    def look(self):
        """Refreshes those answers. Returns the mode they belong to, or None if it just changed."""
        mode = self.mode()
        for rail in self.rail_names():
            for what in ("current", "min", "max", "default"):
                self._rail_int(rail, what)
        self.charge_type()
        self.looked = True
        if self._answers():
            self.answered, self.gone_at = True, None
        elif self.gone_at is None:
            self.gone_at = time.monotonic() if self.answered else -GONE_S
        return mode if self.mode() == mode else None

    # ------------------------------------------------------------ originals

    def _load(self):
        try:
            with open(self.path) as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        if data.get("boot") != self._boot():
            # GPU and CPU settings reset on reboot, so old values mean nothing.
            data.pop("gpu", None)
            data.pop("cpu", None)
            data.pop("asked", None)
            if self.h.asked_only or self.h.caps:      # and there, so do the watts
                data.pop("tdp", None)
        return {k: v for k, v in data.items() if k in PARTS + ("charge", "asked") and v}

    def _boot(self):
        return self.s.read("/proc/sys/kernel/random/boot_id")

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w") as f:
                json.dump({"boot": self._boot(), **self.originals}, f)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e:
            self.log(f"could not save original values: {e}")

    def _remember(self, part, value):
        if part not in self.originals:
            self.originals[part] = value
            self._save()

    # ------------------------------------------------------------ apply / check / restore
    def apply(self, profile, enabled, again=False, tries=3):
        """`enabled(part)` is asked under the lock, right before each write, so a
        switch the user just turned off always wins. `again`: only the watts, and also when
        the files already show them, because the device may do something else."""
        ok = True
        with self._change():
            if (not self.closed and not self.rival and (enabled("tdp") or enabled("cpu"))
                    and self._cores_left_behind()):
                self._set_boost("1")      # nobody chose this, so it is not remembered either
            for part, fn in (("tdp", lambda: self.set_power(*self.goal(profile), tries, again)),
                             ("gpu", lambda: self.set_gpu(profile)),
                             ("cpu", lambda: self.set_cpu(profile))):
                if not self.closed and enabled(part) and (part == "tdp" or not again):
                    ok = fn() and ok
        return ok

    def matches(self, profile, enabled):
        with self.lock:
            return ((not enabled("tdp") or self.holds(*self.goal(profile)))
                    and (not enabled("gpu") or self.gpu_matches(profile))
                    and (not enabled("cpu") or self.cpu_matches(profile)))

    @contextmanager
    def _change(self):
        with self.lock:
            self.busy = True
            try:
                yield
            finally:
                self.busy = False

    def restore(self, part):
        with self._change():
            o = self.originals.get(part)
            if o is None:
                return True
            if part == "tdp":
                ok = self._restore_power(o["mode"], o["rails"], o.get("chosen", True))
            elif part == "gpu":
                ok = self._gpu_write(o["level"], o.get("clocks"))
            elif part == "cpu":
                ok = self.set_cpu(o, remember=False)
            else:
                file = self.charge_file()
                normal = "Standard" if file and file.endswith("types") else 100
                lost = o == UNREADABLE or o == "0" and self.h.charge_zero
                ok = bool(file) and self._put(file, normal if lost else o)
            if ok:
                self.originals.pop(part, None)
                self._save()
            else:
                self.log(f"could not fully restore {part}: {o}")
            return ok

    # ------------------------------------------------------------ TDP
    def mode_path(self):
        for p in self.s.glob("/sys/class/platform-profile/*") if self.h.profile else []:
            if self.s.read(f"{p}/name") == self.h.profile:
                return f"{p}/profile"
        return None

    def mode(self):
        p = self.mode_path()
        return self.s.read(p) if p else None

    def _mode_write(self, mode):
        p = self.mode_path()
        same = bool(p) and self.s.read(p) == mode
        if not p or same and not self.h.asked_only:
            return bool(p)
        if not same:
            self.mode_we_set = mode
        self.mode_writes += 1
        ok = self.s.write(p, mode)
        if self.h.asked_only:
            time.sleep(self.delay * 3)      # watts sent right after it are refused
        return ok

    def modes(self):
        p = self.mode_path()
        return (self.s.read(os.path.dirname(p) + "/choices") or "").split() if p else []

    def pick(self, names):
        """The first of these modes that the device has."""
        have = self.modes()
        return next((m for m in names if m in have), names[0] if names else None)

    def put_mode(self, mode, rails=None):
        """For the diagnosis: sets a mode, and its watts when it is the Custom one."""
        with self.lock:
            ok = self._mode_write(mode)
            if ok and mode == "custom" and rails:
                time.sleep(self.delay)
                for rail, w in rails.items():
                    if w is not None:
                        ok = self._rail_write(rail, w) and ok
            return ok

    def _rail(self, rail, what):
        """(file, how many of its units make a watt). `what`: current, min, max or default."""
        if self.h.attributes:
            folder = f"{ATTRIBUTES}/{self.h.attributes}/attributes"
            if not self.s.exists(folder):      # the number at the end is given out by the kernel
                folder = next(iter(self.s.glob(f"{ATTRIBUTES}/{self.h.attributes.rstrip('0123456789')}*/attributes")), folder)
            return f"{folder}/{rail}/{what}_value", 1
        cap = f"{self.s.hwmon('amdgpu')}/{CAPS[rail]}"
        return cap if what == "current" else f"{cap}_{what}", 1_000_000

    def _rail_int(self, rail, what):
        path, unit = self._rail(rail, what)
        try:
            return int(self._slow(path)) // unit
        except (TypeError, ValueError):
            return None

    def _rail_write(self, rail, watts):
        path, unit = self._rail(rail, "current")
        return self._put(path, watts * unit)

    def rail_names(self):
        if self.h.attributes:
            return self.h.rails
        return tuple(r for r in (PEAK, STEADY) if self.h.caps and self.s.exists(self._rail(r, "current")[0]))

    def _driver(self):
        return not self.h.profile or self.mode_path() is not None

    def _answers(self):
        rails = self.rails().values()
        return bool(rails) and None not in rails

    def takes_watts(self):
        """Whether watts can be chosen here. Older kernels lack the files, and on some
        devices they exist without ever answering. The modes still work then."""
        return self._driver() and self.h.takes_watts and (
            self.gone_at is None or time.monotonic() - self.gone_at < GONE_S)

    def _presets_write(self):
        return any(p.write for p in self.h.presets.values())

    def works(self):
        """Whether the ready-made choices can be offered at all."""
        return bool(self.h.presets) and self._driver() and (self.takes_watts() or not self._presets_write())

    def ready(self, watts=False):
        """The same for this very moment. `watts`: also what someone's own watts need."""
        watts = watts or self._presets_write()
        return self._driver() and (not watts or self.h.takes_watts and (not self.looked or self._answers()))

    def rails(self):
        return {r: self._rail_int(r, "current") for r in self.rail_names()}

    def limits(self, rail, ours=True):
        """(lowest, highest) watts right now. None where the device does not say.
        `ours`: for watts of this app, and not for what was there before it."""
        lo, hi = (self._rail_int(rail, k) for k in ("min", "max"))
        if self.h.caps:
            # Some owners have raised the normal limit of a Steam Deck. It stays as high as it was.
            most = max(self.h.caps[1], self._rail_int(rail, "default") or 0)
            lo = max(self.h.caps[0], lo or 0)
            hi = min(most, hi or most)
        if ours and self.h.least and lo is not None:
            lo = max(lo, self.h.least[RAILS.index(rail)])
        return lo, hi

    def rail_targets(self, watts):
        """The same watts on every rail, or (steady, short, peak), each kept inside its range."""
        watts, out = watts if isinstance(watts, tuple) else (watts,), {}
        for r in self.rail_names():
            lo, hi = self.limits(r)
            v = int(watts[min(RAILS.index(r), len(watts) - 1)])
            v = v if hi is None else min(hi, v)
            out[r] = v if lo is None else max(lo, v)
        return out

    def top(self):
        """The most any rail takes: asking for this gives everything the device has."""
        return max((self.limits(r)[1] or 0 for r in self.rail_names()), default=0) or 30

    def tdp_range(self):
        """What someone can pick for the own watts."""
        lo, hi = self.limits(STEADY)
        return [max(self.h.low, lo or 0), self.top() if self.h.own_to_peak else hi or 30]

    def _brings_watts(self):
        """The firmware loads the watts that belong to a mode, and the files show them."""
        return self.h.own == CUSTOM

    def steady(self):
        """The steady watts in force, or None when the device cannot tell."""
        return None if self.h.asked_only else self.rails().get(STEADY)

    def watts(self, choice, plugged):
        """The steady watts that a choice stands for, or None when nobody knows."""
        if choice == "full":
            return self.rail_targets(self.top()).get(STEADY)
        preset = self.h.presets.get(choice)
        if preset is None or not preset.watts:
            return None
        if preset.write:
            return self.rail_targets(preset.watts).get(STEADY, preset.watts[0])
        return (preset.plugged or preset.watts if plugged else preset.watts)[0]

    def mode_watts(self, mode, plugged):
        """The steady watts of the maker's mode in use, or 0 when nobody knows."""
        id = next((i for i, p in self.h.presets.items() if not p.write and self.pick(p.modes) == mode), None)
        return self.watts(id, plugged) or 0

    def own_mode(self, tdp):
        """The mode for someone's own watts."""
        if not self.h.profile:
            return None
        if self.h.own:
            return self.pick(self.h.own)
        near = min(self.h.presets.values(), key=lambda p: (abs(p.watts[0] - tdp), -p.watts[0]))
        return self.pick(near.modes)

    def goal(self, profile):
        """(mode, watts per rail) for a profile. One with a "mode" is a ready-made choice."""
        if profile.get("mode"):
            return profile["mode"], self.rail_targets(profile["watts"]) if profile.get("watts") else None
        return self.own_mode(profile["tdp"]), self.rail_targets(profile["tdp"])

    def other(self, profile):
        """A profile that is clearly not this one: the most watts, or another mode where it has them already."""
        mode, rails = self.goal(profile)
        most = {**profile, "tdp": self.top()}
        if not profile.get("mode") and self.goal(most)[1] != rails:
            return most
        return {**profile, "mode": self.pick(MIDDLE if mode == self.pick(HIGH) else HIGH), "watts": None}

    def holds(self, mode, rails):
        return (mode is None or self.mode() == mode) and (rails is None or self.rails() == rails)

    def _remember_power(self):
        """The mode and the watts from before the first write, and whether somebody had
        chosen those watts. On the ROG Ally they start at the maximum, whatever the mode."""
        if "tdp" in self.originals:
            return
        rails, chosen, mode = self.rails(), True, self.mode()
        if mode not in self.modes():        # a Claw A8 starts in one that it does not take back
            mode = self.pick(MIDDLE) if self.h.profile else None
        if self.h.asked_only:
            start = {r: self._start(r) for r in rails}
            chosen = rails != start and list(rails.values()) not in self.originals.get("asked", [])
            rails = rails if chosen else start
        self._remember("tdp", {"mode": mode, "rails": rails, "chosen": chosen})

    def _enter_custom(self):
        """Custom has watts of its own. Keep the ones from before our first change."""
        o = self.originals.get("tdp")
        if self._brings_watts() and o and o["mode"] != "custom" and "custom" not in o and self.mode() == "custom":
            o["custom"] = self.rails()
            self._save()

    def _ours_in_custom(self, ours):
        """Notes that Custom holds our watts now, or no longer does."""
        o = self.originals.get("tdp", {})
        if o.get("custom") and o.get("ours", False) != ours:
            o["ours"] = ours
            self._save()

    def _leave_custom(self, mode, for_good=False):
        """Puts them back while they can still be written, or somebody who picks Custom
        later would find ours. Some BIOS versions even keep one set for all modes.
        `for_good`: also if a button has left Custom in the meantime."""
        o = self.originals.get("tdp", {})
        if not o.get("custom") or mode == "custom":
            return
        if for_good and o.get("ours") and self.mode() != "custom":
            self._mode_write("custom")
            time.sleep(self.delay)
        if self.mode() == "custom" and self._write_rails(o["custom"]):
            self._ours_in_custom(False)

    def _write_rails(self, rails):
        """Old values, kept inside today's limits."""
        old = {}
        for r, w in rails.items():
            lo, hi = self.limits(r, ours=False)
            if w is None or w < (lo or 1):      # seen on a Claw: 0 after a start, and then refused
                w = self._rail_int(r, "default")
            if w:
                old[r] = min(hi or w, w)
        for attempt in range(3):
            if attempt:
                self._listen_again()
            ok = all([self._rail_write(r, w) for r, w in old.items()])
            if not self.h.takes_once:
                return ok
            time.sleep(self.delay)      # it drops a second value without a word, so look
            if ok and all(self._rail_int(r, "current") == w for r, w in old.items()):
                return True
        return False

    def _listen_again(self):
        """Some take new watts only once while Custom is on. Leaving it and coming back helps."""
        if self.h.takes_once and self.mode() == "custom":
            for mode in (self.pick(LOW), "custom"):
                self._mode_write(mode)
                time.sleep(self.delay)

    def _start(self, rail):
        """What the driver shows for a rail before anybody asked for something."""
        return self._rail_int(rail, "default") or self._rail_int(rail, "max")

    def _note_asked(self, rails):
        """The ROG Ally's driver keeps one set for the battery and one for the charger, and
        shows it long after we left. So that nobody takes ours for somebody's choice."""
        asked, new = self.originals.get("asked", []), list(rails.values())
        if self.h.asked_only and new not in asked:
            self.originals["asked"] = [*asked[-19:], new]
            self._save()

    def set_power(self, mode, rails, retries=3, again=False):
        if mode and mode not in self.modes():
            return False
        if rails is None:
            self._remember_power()
            way = self.leaving if self.mode() == "custom" and mode != "custom" else None
            if way == "first":
                self._write_rails(self.leaving_with)
                time.sleep(self.LEAVE_S)
            elif way != "direct":
                self._leave_custom(mode)
            if way == "wait":
                time.sleep(self.LEAVE_S)
            self._mode_write(mode)      # the firmware loads the watts that belong to it
            if way == "around":
                for step in (self.pick(LOW if mode != self.pick(LOW) else MIDDLE), mode):
                    time.sleep(self.LEAVE_S)
                    self._mode_write(step)
            time.sleep(self.delay)
            return self.mode() == mode
        if not self.ready(watts=True):
            return False
        self._remember_power()
        self._note_asked(rails)
        self.asked = rails.get(STEADY)
        for attempt in range(retries):
            if attempt:
                self._listen_again()
            if mode and self.mode() != mode:
                self._mode_write(mode)
                time.sleep(self.delay)
                self._enter_custom()
            if mode == "custom":
                self._ours_in_custom(True)
            for rail, watts in rails.items():
                if self.closed:
                    return False
                if again or not self._brings_watts() or self._rail_int(rail, "current") != watts:
                    self._rail_write(rail, watts)
                    time.sleep(self.delay)
            if self.holds(mode, rails):
                return True
            time.sleep(self.delay * (attempt + 1))
        self.log(f"{rails} not confirmed: mode={self.mode()} rails={self.rails()}")
        return False

    # Only a test version sets this, see "limits" in lab.py. On a real Legion Go the chip still used 30 W in Indie
    # after it came from Custom, although all files said 8. None: the way it always was.
    leaving, leaving_with, LEAVE_S = None, None, 1.5

    def set_tdp(self, tdp):
        return self.set_power(*self.goal({"tdp": tdp}))

    def _restore_power(self, mode, rails, chosen):
        """Back to what was there before the first write."""
        if not self.h.profile:
            return self._write_rails(rails)
        if not mode:
            return True
        if self._brings_watts():        # the firmware reloads the watts of that mode
            self._leave_custom(mode, for_good=True)
            return self._mode_write(mode) and (mode != "custom" or self._write_rails(rails))
        if self.h.asked_only and not chosen:
            self._write_rails(rails)    # so that the files say again what they said at first
            return self._mode_write(mode)      # and this brings back the maker's real watts
        return self._mode_write(mode) and self._write_rails(rails)

    # ------------------------------------------------------------ GPU
    def _gpu(self):
        d = self.s.glob("/sys/class/drm/card*/device/power_dpm_force_performance_level")
        return os.path.dirname(d[0]) if d else None

    def gpu_level(self):
        d = self._gpu()
        return self.s.read(f"{d}/power_dpm_force_performance_level") if d else None

    def _clock_lines(self):
        d = self._gpu()
        return (self.s.read(f"{d}/pp_od_clk_voltage") or "").splitlines() if d else []

    @staticmethod
    def _mhz(text):
        return [int(x.lower().replace("mhz", "")) for x in text.split() if x.lower().endswith("mhz")]

    def gpu_range(self):
        for line in self._clock_lines():
            if line.strip().startswith("SCLK:") and len(self._mhz(line)) == 2:
                return self._mhz(line)
        return [800, 2700]

    def gpu_clocks(self):
        """The [min, max] in force, or None when the driver does not list it."""
        lines = [x.strip() for x in self._clock_lines()]
        if "OD_SCLK:" not in lines:
            return None
        i = lines.index("OD_SCLK:")
        found = [self._mhz(x) for x in lines[i + 1:i + 3]]
        return [f[0] for f in found] if len(found) == 2 and all(found) else None

    def _gpu_clocks_for(self, p):
        if p.get("gpuMode") != "RANGE":
            return None
        lo, hi = self.gpu_range()

        def clamp(v):
            return max(lo, min(hi, int(v)))
        low = clamp(p.get("minGpuFrequency", lo))
        return [low, max(low, clamp(p.get("maxGpuFrequency", hi)))]

    def gpu_matches(self, p):
        if p.get("gpuMode") == "BALANCE":
            return True    # automatic means hands off, Steam's own GPU slider included
        level = self.gpu_level()
        if level != GPU_LEVEL.get(p.get("gpuMode"), "auto"):
            return level is None
        want, have = self._gpu_clocks_for(p), self.gpu_clocks()
        return want is None or have is None or want == have

    def _gpu_write(self, level, clocks):
        d = self._gpu()
        if not d or not level:
            return False
        od, lv = f"{d}/pp_od_clk_voltage", f"{d}/power_dpm_force_performance_level"
        ok = True
        if self.gpu_level() == "manual" and level != "manual":
            self.s.write(od, "r")   # drop our clock limits before leaving manual
            self.s.write(od, "c")
        ok = self.s.write(lv, level)
        if level == "manual" and clocks:
            for cmd in (f"s 0 {clocks[0]}", f"s 1 {clocks[1]}", "c"):
                ok = self.s.write(od, cmd) and ok
        return ok

    def set_gpu(self, p):
        level = self.gpu_level()
        if level is None:
            return True      # nothing to set here, and the panel does not offer it
        self._remember("gpu", {"level": level, "clocks": self.gpu_clocks() if level == "manual" else None})
        return self._gpu_write(GPU_LEVEL.get(p.get("gpuMode"), "auto"), self._gpu_clocks_for(p))

    # ------------------------------------------------------------ CPU
    def cpu_options(self):
        f = f"{CPU}/cpu0/cpufreq"
        return {
            "governors": (self.s.read(f"{f}/scaling_available_governors") or "").split(),
            "epps": (self.s.read(f"{f}/energy_performance_available_preferences") or "").split(),
            "smt_supported": False,     # only for the page of 2.7, see set_cpu
            "boost_supported": self.s.exists(BOOST),
            "threads": self._threads(),
        }

    def _threads(self):
        """How many threads the processor has, also while some are off."""
        try:
            parts = [p.split("-") for p in self.s.read(f"{CPU}/present").split(",")]
            return sum(int(p[-1]) - int(p[0]) + 1 for p in parts)
        except (AttributeError, ValueError):
            return None

    def cpu_state(self):
        f = f"{CPU}/cpu0/cpufreq"
        return {"cpuBoost": self.s.read(BOOST) == "1" and not self._cores_left_behind(),
                "powerGovernor": self.s.read(f"{f}/scaling_governor"),
                "epp": self.s.read(f"{f}/energy_performance_preference")}

    def _cores_left_behind(self):
        """Cores without boost although it is on. SimpleDeckyTDP switches them off one by one,
        and they stay off when it goes, until a restart."""
        return [f for f in self.s.glob(BOOSTS) if self.s.read(f) == "0"] if self.s.read(BOOST) == "1" else []

    def _set_boost(self, want):
        ok = self.s.write(BOOST, want)      # Linux brings every core in line, also when it had this number before
        for f in self._cores_left_behind():
            self.s.write(f, "1")            # an older one does not
        self._free_the_cores(want == "1")
        return ok

    def _cpu_for(self, p):
        mode = p.get("cpuMode", "manual")
        if mode == "auto":     # as it was before this plugin changed anything
            return self.originals.get("cpu") or self.cpu_state()
        return CPU_VALUES.get(mode, p)

    def cpu_matches(self, p):
        if p.get("cpuMode") == "auto":
            return True
        p = self._cpu_for(p)
        st, opt = self.cpu_state(), self.cpu_options()
        if opt["boost_supported"] and st["cpuBoost"] != bool(p.get("cpuBoost", True)):
            return False
        if p.get("powerGovernor") in opt["governors"] and st["powerGovernor"] != p["powerGovernor"]:
            return False
        # With the performance governor the driver pins EPP to performance.
        return (st["powerGovernor"] == "performance" or p.get("epp") not in opt["epps"]
                or st["epp"] == p["epp"])

    def _free_the_cores(self, boost):
        """If the device slept without boost, Linux keeps every core at its base speed even
        after boost is back: its cooling limit was worked out while the top speed was lower.
        Setting the same limit again cures it. Found and measured by the maker of Decky Ally
        Companion (MIT)."""
        for kind in self.s.glob("/sys/class/thermal/cooling_device*/type") if boost else []:
            state = kind[:-len("type")] + "cur_state"
            now = self.s.read(state) if self.s.read(kind) == "Processor" else None
            if now is not None:
                self.s.write(state, now)

    def set_cpu(self, p, remember=True):
        if remember:
            self._remember("cpu", {**self.cpu_state(), "cpuBoost": self.s.read(BOOST) == "1"})
        # Up to 2.7 half of the threads could be switched off. Handhelds can freeze when they
        # wake up like that, so this only brings back what such a version left behind.
        if self.originals.get("cpu", {}).get("smt") and self.s.read(SMT) == "off":
            self.s.write(SMT, "on")
        p = self._cpu_for(p)
        opt = self.cpu_options()
        ok = True
        if opt["boost_supported"]:
            boost = bool(p.get("cpuBoost", True))
            if self.cpu_state()["cpuBoost"] != boost:
                ok = self._set_boost("1" if boost else "0") and ok
        gov, epp = p.get("powerGovernor"), p.get("epp")
        todo = [("scaling_governor", gov, gov in opt["governors"]),
                ("energy_performance_preference", epp, epp in opt["epps"] and gov != "performance")]
        for name, value, wanted in todo:
            for f in self.s.glob(f"{CPU}/cpu[0-9]*/cpufreq/{name}") if wanted else []:
                ok = (self.s.read(f) == value or self.s.write(f, value)) and ok
        return ok

    # ------------------------------------------------------------ charge limit
    def charge_file(self):
        """Lenovo's kernel driver takes a word, the others the percentage to stop at."""
        bat, deck = hw.battery(self.s), self.s.hwmon("steamdeck_hwmon")
        files = [f"{bat}/charge_types", f"{bat}/charge_control_end_threshold"]
        files += [f"{deck}/max_battery_charge_level"] if deck else []
        return next((f for f in files if self.s.exists(f)), None)

    def charge_type(self):
        """The selected charge type (the kernel marks it with brackets), or a percentage.
        Some firmware refuses to tell when Windows had switched on two at once. Writing
        one of them still works and cures that."""
        f = self.charge_file()
        v = (self._slow(f) or UNREADABLE) if f else None
        return v.split("[")[1].split("]")[0] if v and "[" in v else v

    def charge_limited(self):
        v = self.charge_type()
        return (v == "Long_Life" or v == "0" and self.h.charge_zero
                or bool(v and v.isdecimal() and 0 < int(v) <= CHARGE_TO))

    def charge_stops_at(self):
        """Percent. Near that the battery may go down on purpose, also on the charger."""
        v = self.charge_type() or ""
        return int(v) if v.isdecimal() and 0 < int(v) < 100 else CHARGE_TO if self.charge_limited() else 100

    def limit_charge(self, again=False):
        """`again` is for a battery that charges on although the file still has the limit."""
        cur = self.charge_type()
        if cur is None or not self.h.charge_limit:
            return False
        if self.charge_limited() and cur != "0" and not again:
            return True
        self._remember("charge", cur)
        file = self.charge_file()
        if again and file.endswith("charge_level"):
            self._put(file, 100)      # a Steam Deck may skip a number that it already has
        return self._put(file, "Long_Life" if file.endswith("types") else CHARGE_TO)

    def charge_once(self):
        """Up to 100 % for now. The limit stays ours, and limit_charge puts it back."""
        cur, file = self.charge_type(), self.charge_file()
        if cur is None or not self.h.charge_limit:
            return False
        self._remember("charge", cur)
        full = "100"
        if file.endswith("types"):
            full = "Fast" if self.originals["charge"] == "Fast" else "Standard"
        return cur == full or self._put(file, full)

    def charge_fully(self):
        """For handhelds that stop at about 80% although nobody asked for a limit."""
        if not self.h.charge_zero or self.charge_type() is None:
            return False
        return self.charge_type() == "100" or self._put(self.charge_file(), 100)

    # ------------------------------------------------------------ profiles
    def current_profile(self):
        """A profile that describes the device as it is now, so that turning a
        control on changes nothing until a value is moved."""
        lo, hi = self.gpu_range()
        level = self.gpu_level()
        clocks = self.gpu_clocks() or [lo, hi]
        tmin, tmax = self.tdp_range()
        return {
            "tdp": max(tmin, min(tmax, self.steady() or 15)),
            "gpuMode": {"low": "BATTERY", "manual": "RANGE", "high": "MAX"}.get(level, "BALANCE"),
            "minGpuFrequency": clocks[0], "maxGpuFrequency": clocks[1],
            "fan": None, "power": None, "cpuMode": "auto",
            **self.cpu_state(),
        }


class HeatCap:
    """Optional: lowers the TDP step by step while the device stays too hot."""
    STEP_W, COOL_DELTA = 3, 8
    EMERGENCY_C, EMERGENCY_EVERY_S, EMERGENCY_HOLD_S = 92, 60, 5

    def __init__(self, event=None, floor=15):
        self.event = event or (lambda code, **kw: None)
        self.floor = floor      # never below these watts
        self.cap = None
        self._hot = self._cool = self._emergency = None
        self._last = -1e9

    def clear(self):
        if self.cap is not None:
            self.event("heat_cap_off")
        self.cap = self._hot = self._cool = self._emergency = None

    def tick(self, now, temp, limit, interval, base):
        if temp is None:
            self._hot = self._cool = self._emergency = None
            return self.cap
        self._hot = (self._hot or now) if temp >= limit else None
        self._cool = (self._cool or now) if temp <= limit - self.COOL_DELTA else None
        self._emergency = (self._emergency or now) if temp >= self.EMERGENCY_C else None
        since = now - self._last
        urgent = (self._emergency is not None and now - self._emergency >= self.EMERGENCY_HOLD_S
                  and since >= self.EMERGENCY_EVERY_S)
        gradual = self._hot is not None and now - self._hot >= interval and since >= interval
        current = base if self.cap is None else min(base, self.cap)
        if urgent or gradual:
            new = max(self.floor, current - self.STEP_W)
            if new < current:
                self.cap, self._last = new, now
                self.event("heat_cap", watts=new, temp=temp)
        elif self.cap is not None and self._cool is not None and now - self._cool >= interval and since >= interval:
            self._last = now
            if self.cap + self.STEP_W >= base:
                self.clear()
            else:
                self.cap += self.STEP_W
        return self.cap
