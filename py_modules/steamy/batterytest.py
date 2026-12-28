"""The battery test: from full to almost empty under a steady load, adding up what the battery really gives.

The battery's own health number is an estimate that it keeps. This measures: the watts that leave
the battery, once a second, over hours. To compare one test with the next, everything that uses
power stays the same: the same power choice and fan, the same screen brightness, no game. And
because even then a handheld uses more or less from minute to minute, this app adds work for the
processor, as much as it takes to stay at the same watts.

The watts come from the battery's own sensor. So a test shows what a battery gives and whether it
drops or dies early. It is no laboratory.

All of it is on disk while it runs: a worn battery can switch the handheld off at any moment, and
that is a result too. The screen going dark and falling asleep are Steam's timers, which only the
page can change. It asks here what they were, see `timers`.
"""

import hashlib
import json
import os
import threading
import time

TARGET_W = 18.0      # out of the battery. More than an idle handheld takes, less than a big game
CHOICE = "middle"    # the power choice, and the fan that comes with it
BRIGHT = 0.4         # of full brightness
FULL, NEARLY = 99, 95     # percent. Some batteries never say 100
SETTLED_S = 120      # nearly full, and no more goes in for so long: that is full
STOP = 5             # percent. The end: enough is left to find a charger
HOT_C = 88           # no extra work above that
WAIT_S = 12 * 3600   # a battery does not stay without its charge limit for longer
SAVE_S, ROW_S = 10, 60
OFF_S = 120          # after the end, before it switches off: time for somebody to say no
LONGEST_S = 5        # between two looks. More than that: it slept, or stood still
LEAST = 60           # percent used, for a word about the whole battery
FELL, FELL_S = 5, 60      # percent within seconds. A good battery needs many minutes for that
NEAR = 0.1           # of the average: a minute this close to it was steady
KEEP = 10            # results


class Load:
    """Work for the processor, between 0 (none) and 1. The hashing runs outside of Python's lock, so
    the rest of the app goes on, and at the lowest priority. Each thread works for its share of a short
    beat, and they take turns: all at once, the watts would jump between much and nothing."""
    BEAT_S = 0.02

    def __init__(self, threads=None):
        self.share, self._stop = 0.0, None
        self.threads = threads or max(1, min(8, len(os.sched_getaffinity(0)) // 2))

    def start(self):
        if self._stop is None:
            self.share, self._stop = 0.0, threading.Event()
            for i in range(self.threads):
                threading.Thread(target=self._work, args=(self._stop, i / self.threads), daemon=True).start()

    def stop(self):
        if self._stop is not None:
            self._stop.set()
        self.share, self._stop = 0.0, None

    def _work(self, stop, turn):
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
        except OSError:
            pass
        block = bytes(1 << 19)
        while not stop.is_set():
            at = (time.perf_counter() / self.BEAT_S + turn) % 1      # where in the beat it is
            if at < self.share:
                hashlib.sha256(block).digest()
            else:
                stop.wait((1 - at) * self.BEAT_S if self.share else 0.1)

    def steer(self, watts, hot, target=TARGET_W, pace=1):
        """Slowly, because the battery's number can be seconds old. `pace`: for a number that is not."""
        step = -0.05 if hot else pace * max(-0.02, min(0.02, 0.04 * (target - watts) / target))
        self.share = max(0.0, min(1.0, self.share + step))


class Screen:
    """The same brightness all the time, and the old one back."""

    def __init__(self, sys_):
        self.s, self.refused = sys_, 0

    def plan(self):
        """{file: [before, ours]}"""
        self.refused = 0
        out = {}
        for f in self.s.glob("/sys/class/backlight/*/brightness"):
            now, full = self.s.int(f), self.s.int(f.replace("/brightness", "/max_brightness"))
            if now is not None and full:
                out[f] = [now, max(1, round(full * BRIGHT))]
        return out

    def hold(self, plan):
        for f, (_, ours) in plan.items():
            if self.s.int(f) != ours and self.refused < 5:
                self.refused += not self.s.write(f, ours)

    def holds(self, plan):
        """None: this handheld does not let us."""
        return all(self.s.int(f) == ours for f, (_, ours) in plan.items()) if plan and self.refused < 5 else None

    def back(self, plan):
        for f, (before, ours) in plan.items():
            if self.s.int(f) == ours:
                self.s.write(f, before)


def boot(s):
    return s.read("/proc/sys/kernel/random/boot_id")


class BatteryTest:
    """`state`: None, "waiting" (for a full battery and for Start), "ready" (pull the plug), "running"."""

    def __init__(self, sys_, folder, log=None, load=None):
        self.s, self.log = sys_, log or (lambda msg: None)
        self._lock = threading.RLock()      # it is saved in a thread, and can end meanwhile
        self.path = os.path.join(folder, "battery-test.json")
        self.results_path = os.path.join(folder, "battery-tests.json")
        self.load, self.screen = load or Load(), Screen(sys_)
        self.state, self.run = None, None
        self.since = self._idle_since = None
        self.full = self._told = False
        kept = self._read(self.path)
        kept = kept if isinstance(kept, dict) else {}
        self.timers = kept.get("timers") if isinstance(kept.get("timers"), dict) else None
        results = self._read(self.results_path)
        self.results = [r for r in results if isinstance(r, dict) and "reason" in r][-KEEP:] if isinstance(results, list) else []
        self._left_behind(kept.get("run"))

    # ------------------------------------------------------------ on disk
    def _read(self, path):
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _write(self, path, data):
        """Down to the disk itself: the power can be gone a second later. The old file stays whole
        until the new one is."""
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w") as f:
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(path + ".tmp", path)
            folder = os.open(os.path.dirname(path), os.O_RDONLY)      # the new name counts only once this is down too
            try:
                os.fsync(folder)
            finally:
                os.close(folder)
            return True
        except OSError as e:
            self.log(f"could not save the battery test: {e}")
            return False

    def save(self):
        with self._lock:
            return self._save()

    def _save(self):
        run = self.run
        if run is None and self.timers is None:
            try:
                os.remove(self.path)
            except FileNotFoundError:
                pass
            except OSError as e:
                self.log(f"could not remove the finished battery test: {e}")
            return True
        return self._write(self.path, {"run": run, "timers": self.timers})

    def _left_behind(self, run):
        """The app was cut off in the middle of a test."""
        if not isinstance(run, dict):
            return
        try:
            self.run = run
            self.screen.back(run["screen"])
            self._close("interrupted" if run["boot"] == boot(self.s) else "died")
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            self.log(f"a battery test cannot be read: {e}")
            self.run = None
            self.save()

    def keep_timers(self, timers):
        """What Steam's timers were, before the page switches them off. None: they are back.
        The first value counts: later ones are ours."""
        timers = timers and {**timers, **(self.timers or {})}
        if timers != self.timers:
            self.timers = timers
            return self.save()
        return True

    # ------------------------------------------------------------ the test
    @property
    def running(self):
        return self.state == "running"

    @property
    def fills(self):
        """The charge limit has to wait."""
        return self.state in ("waiting", "ready")

    def begin(self, now):
        self.state, self.since, self._idle_since = "waiting", now, None
        self.full = self._told = False

    def start(self):
        """Somebody pressed Start. It runs as soon as the charger is out."""
        if self.state == "waiting" and self.full:
            self.state = "ready"
            return True
        return False

    def look(self, now, s, game=False, fresh=(None, None)):
        """Once a second. Returns "full", "running" or the reason of the end when that just happened.
        `s`: the sensors. `fresh`: (watt-hours when new, volts), as the battery
        states them. The maker's milliampere-hours are the one divided by the other."""
        percent, plugged, watts = s.get("battery_pct"), s.get("ac_online"), s.get("battery_w")
        if self.fills:
            return self._wait(now, percent, plugged, watts, s.get("battery_status"), game, fresh)
        if not self.running:
            return None
        run, past = self.run, now - self._last
        self._last = now
        if plugged:
            return self.end("plugged")
        if game:
            return self.end("game")
        if percent is None or watts is None:
            self._blind += past
            return self.end("unreadable") if self._blind > 60 else None
        self._blind = 0
        if past > LONGEST_S:
            # Nobody measured what it used in that time, so those percent do not count either.
            run["slept_s"] += round(past)
            run["unseen"] += max(0, run["end"] - percent)
            self._recent.clear()
        else:
            run["seconds"] += past
            run["wh"] += max(0.0, -watts) * past / 3600
            self._minute.append(max(0.0, -watts))
            self._recent = [(t, p) for t, p in self._recent if now - t <= FELL_S] + [(now, percent)]
            fell = self._recent[0][1] - percent
            if fell >= FELL and fell > (run["fell"][0] - run["fell"][1] if run["fell"] else 0):
                run["fell"] = [self._recent[0][1], percent]
        run["end"] = min(run["end"], percent)
        run["volts"][1] = self._volts() or run["volts"][1]
        self.load.steer(-watts, (s.get("control_temp") or 0) >= HOT_C)
        self.screen.hold(run["screen"])
        if now - self._row_at >= ROW_S and self._minute:
            run["rows"].append([round(run["seconds"]), percent, self._volts(), round(sum(self._minute) / len(self._minute), 1)])
            self._row_at, self._minute = now, []
        if percent <= STOP:
            return self.end("finished")
        return None

    def _wait(self, now, percent, plugged, watts, status, game, fresh):
        if now - self.since > WAIT_S:
            self.state = None
            return "waited"
        if percent is None:
            return None
        still = percent >= NEARLY and plugged and abs(watts or 0) < 1
        self._idle_since = (self._idle_since or now) if still else None
        if self.state == "ready" and not plugged and not game and percent >= NEARLY:
            return self._start(now, percent, fresh)
        settled = self._idle_since is not None and now - self._idle_since >= SETTLED_S
        # Full stays full for as long as it is plugged in: it may sink a little.
        self.full = bool(plugged) and (percent >= FULL or percent >= NEARLY and (self.full or status == "Full" or settled))
        if game or not self.full:
            self.state = "waiting"
        if self.full and not self._told:
            self._told = True
            return "full"
        return None

    def _start(self, now, percent, fresh):
        volts = self._volts()
        self.run = {"at": round(time.time()), "boot": boot(self.s), "screen": self.screen.plan(), "start": percent, "end": percent,
                    "seconds": 0, "wh": 0.0, "volts": [volts, volts], "slept_s": 0, "unseen": 0, "fell": None, "fresh": fresh[0], "nominal": fresh[1], "rows": []}
        if not self.save():      # what cannot be written down cannot be put back
            self.state = self.run = None
            return "disk"
        self.state = "running"
        self._last = self._row_at = now
        self._blind, self._minute, self._recent = 0, [], []
        self.load.start()
        return "running"

    def _volts(self):
        from .hw import battery
        return self.s.num(f"{battery(self.s)}/voltage_now", 1_000_000, 2)

    def end(self, reason):
        """Everything of ours is put back. What was measured until now is kept."""
        self.load.stop()
        was, self.state = self.state, None
        if was != "running":
            return reason
        self.screen.back(self.run["screen"])
        self._close(reason)
        return reason

    def _close(self, reason):
        with self._lock:
            r = result(self.run, reason)
            # Somebody who was not there gets to see it later.
            r["seen"] = reason not in ("finished", "died") and r["whole"] is None
            if r["used"] > 0 and r["seconds"] >= 60:
                self.results = (self.results + [r])[-KEEP:]
                self._write(self.results_path, self.results)
            self.run = None
            self._save()

    @property
    def unseen(self):
        return bool(self.results) and self.results[-1].get("seen") is False

    def seen(self):
        if self.unseen:
            self.results[-1]["seen"] = True
            self._write(self.results_path, self.results)

    def view(self):
        run = self.run
        return {"state": self.state, "full": self.full, "unseen": self.unseen, "last": self.results[-1] if self.results else None,
                "older": [{k: v for k, v in r.items() if k != "rows"} for r in self.results[-4:-1]][::-1],
                "run": run and self.running and {
                    "start": run["start"], "end": run["end"], "seconds": round(run["seconds"]), "wh": round(run["wh"], 1),
                    "left_s": self._left(run), "aim_w": round(TARGET_W), "bright": round(BRIGHT * 100),
                    "set": {"screen": self.screen.holds(run["screen"]), "load": self._even(run["rows"])}} or None}

    @staticmethod
    def _even(rows):
        """Whether the load has found its watts: two minutes in a row were alike."""
        return any(abs(a[3] - b[3]) <= 0.05 * b[3] for a, b in zip(rows, rows[1:]))

    def _left(self, run):
        used = run["start"] - run["end"] - run["unseen"]
        return round((run["end"] - STOP) * run["seconds"] / used) if used >= 5 else None


def result(run, reason):
    """What the test says. `whole`: watt-hours of the whole battery, worked out from the part that
    was used, so an estimate. `new_lasts_s`: how long a new one would have given the same watts."""
    used = max(0, run["start"] - run["end"] - run["unseen"])
    hours = run["seconds"] / 3600
    average = run["wh"] / hours if hours else 0
    enough = used >= LEAST and reason != "unreadable"
    whole = run["wh"] / used * 100 if enough else None
    fresh, nominal = run["fresh"], run["nominal"]
    lost = max(0, fresh - whole) if whole and fresh else None

    def mah(wh):
        return round(wh / nominal * 1000) if wh is not None and nominal else None
    rows = run["rows"]
    steady = [abs(r[3] - average) <= NEAR * average for r in rows[5:]]      # the first minutes are for finding the load
    return {"at": run["at"], "reason": reason, "start": run["start"], "end": run["end"], "used": used, "seconds": round(run["seconds"]),
            "wh": round(run["wh"], 1), "watts": round(average, 1), "volts": run["volts"], "slept_s": run["slept_s"], "fell": run["fell"],
            "whole": whole and round(whole, 1), "new_wh": fresh, "lost": None if lost is None else round(lost, 1),
            "mah": {"whole": mah(whole), "new": mah(fresh), "lost": mah(lost)}, "new_lasts_s": round(fresh * used / 100 / average * 3600) if whole and fresh and average else None,
            "percent": min(100, round(whole / fresh * 100)) if whole and fresh else None,
            "steady": sum(steady) >= 0.9 * len(steady) if steady else None,
            "rows": rows[::max(1, -(-len(rows) // 120))]}
