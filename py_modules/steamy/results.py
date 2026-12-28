"""What happened during a test, second by second, and the way to send it.

It goes to a private mailbox of the owner of this app, which only takes reports in, and only for somebody who
started the full diagnostic or pressed Send report. There is no key in this app.
"""

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from collections import deque

from . import anyreport, lab, update

BEFORE_S, AFTER_S = 90, 10   # seconds kept from before a test, and recorded after it
MOST = 3600                  # rows
NOTE = 1000                  # letters that somebody can write along
MAILBOX = "mailbox.txt"      # where reports go, a file next to this app's code on GitHub. See mailbox/README.md
BULK = ("rows", "programs", "names", "numbers", "bursts", "graphics", "report", "events")      # what nobody needs any more once it is sent
MOST_BYTES = 1_700_000       # that it takes
RUNS = 8                     # tests kept until they are sent
PROGRAMS_S = 5               # how often it looks which programs are at work, and at all other numbers
SAVE_S = 60                  # how often a run is saved while it goes on
BUSIEST = 8
AGAIN_S, LATER_S = 15 * 60, 6 * 3600     # until the next try to send, and when more than the internet was in the way
TICKS = os.sysconf("SC_CLK_TCK")
SEEN = ("apu_w", "battery_w", "cpu_c", "gpu_c", "board_c", "nvme_c", "gpu_busy", "gpu_mhz", "cpu_mhz")
WHAT = ("test", "part", "target_w", "work", "fan", "page")      # `page`: whether our page was on the screen
COLUMNS = ("second", *WHAT, "rpm", "cpu_busy", "interrupts", "switches", "energy_w", "battery_pct", "charger", *SEEN)


class Recorder:
    def __init__(self, sys_, path):
        self.s, self.path = sys_, path
        self.rows, self.programs = deque(maxlen=BEFORE_S), []
        self.on, self._until, self._begin = False, None, None
        self._cpu = self._each = self._count = None
        self.everything, self.names, self.numbers = lab.Everything(sys_, anyreport.sensor_name), [], []
        self._looked = -1e9
        try:
            with open(path) as f:
                kept = json.load(f)
        except (OSError, ValueError):
            kept = []
        self.runs = [kept] if isinstance(kept, dict) else kept or []      # the first test version kept one only
        for run in self.runs:
            if run["ended"] == "running":       # Steam, the app or the whole handheld stopped in the middle
                run["ended"] = "interrupted"
            if run["sent"] and run.get("agreed"):
                for k in BULK:
                    run.pop(k, None)

    @property
    def last(self):
        return self.runs[-1] if self.runs else None

    def unsent(self):
        return [r for r in self.runs if not r["sent"]]

    def ready(self):
        """Those that go out by themselves: a full diagnostic that somebody started, once it got to its end. What
        was measured before it was stopped, and went on later, belongs to it."""
        agreed = [r for r in self.unsent() if r.get("agreed")]
        return agreed if any(r.get("complete") for r in agreed) else []

    def _busy(self):
        """Percent of the whole processor since the last look."""
        try:
            now = [int(v) for v in self.s.read("/proc/stat").splitlines()[0].split()[1:9]]
        except (AttributeError, IndexError, ValueError):
            return None
        before, self._cpu = self._cpu, now
        if before is None or sum(now) <= sum(before):
            return None
        idle = now[3] + now[4] - before[3] - before[4]
        return round(100 * (1 - idle / (sum(now) - sum(before))), 1)

    def _counts(self, now):
        """Per second: interrupts, changes between programs, and the watts by the processor's own energy counter."""
        words = dict(line.split()[:2] for line in (self.s.read("/proc/stat") or "").splitlines() if line.startswith(("intr", "ctxt")))
        new = now, self.s.int(lab.ENERGY), *(int(words[k]) if k in words else None for k in ("intr", "ctxt"))
        old, self._count = self._count, new
        if old is None or now <= old[0]:
            return None, None, None
        energy, interrupts, switches = (None if a is None or b is None or b < a else (b - a) / (now - old[0]) for a, b in zip(old[1:], new[1:]))
        return interrupts and round(interrupts), switches and round(switches), energy and round(energy / 1e6, 2)

    def _programs(self, now):
        """The busiest ones, in percent of one core."""
        each = {}
        for path in self.s.glob("/proc/[0-9]*/stat"):
            name, _, rest = (self.s.read(path) or "").rpartition(") ")
            rest = rest.split()
            if len(rest) > 12:
                each[path] = name.partition("(")[2], int(rest[11]) + int(rest[12])
        before, self._each = self._each, each
        past, self._looked = now - self._looked, now
        if before is None:
            return []
        used = [(name, round(100 * (ticks - before[p][1]) / TICKS / past, 1)) for p, (name, ticks) in each.items() if p in before]
        return sorted((u for u in used if u[1] >= 1), key=lambda u: -u[1])[:BUSIEST]

    def look(self, now, sensors, what, rpm, running):
        """Once a second. True when a run was just completed."""
        if running and not self.on:
            self.on, self._begin, self._until = True, now, None
            self.rows = deque(self.rows, maxlen=MOST)
            self.programs = [p for p in self.programs if now - p[0] <= BEFORE_S]
            self.names, self.numbers = [], []
        self.rows.append((now, *(what.get(k) for k in WHAT), rpm, self._busy(), *self._counts(now),
                          sensors.get("battery_pct"), int(bool(sensors.get("ac_online"))), *(sensors.get(k) for k in SEEN)))
        if now - self._looked >= PROGRAMS_S:
            self.programs = self.programs[-(MOST // PROGRAMS_S):] + [(now, self._programs(now))]
            if running:
                self._numbers(now)
        if not self.on or running:
            return False
        self._until = self._until or now + AFTER_S
        if now < self._until:
            return False
        self.on = False
        return True

    def _numbers(self, now):
        found = dict(self.everything.look())
        self.names += [n for n in found if n not in self.names]
        self.numbers.append((now, [found.get(n) for n in self.names]))

    def keep(self, about, over=True):
        """`over`: False for one that goes on, so that a crash or an empty battery loses little of it."""
        begin = self._begin
        run = {**about, "begin": round(begin, 1), "at": round(time.time()), "sent": False, "columns": COLUMNS,
               "rows": [(round(r[0] - begin), *r[1:]) for r in self.rows],
               "programs": [(round(at - begin), found) for at, found in self.programs],
               "names": self.names, "numbers": [(round(at - begin), found) for at, found in self.numbers]}
        run["summary"] = lab.summary(run["rows"], COLUMNS)
        before = [r for r in self.unsent() if r.get("begin") != run["begin"]]
        self.runs = [*before, json.loads(json.dumps(run, default=str))][-RUNS:]
        if over:
            self.rows = deque(self.rows, maxlen=BEFORE_S)
        return self.save()

    def save(self):
        try:
            with open(self.path + ".tmp", "w") as f:
                json.dump(self.runs, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(self.path + ".tmp", self.path)
            return True
        except OSError:
            return False


class SendError(Exception):
    """Its text is a code, see WHY in developer.tsx."""


def mailbox(fetch):
    """Its address."""
    try:
        address = fetch(MAILBOX).decode().strip()
    except update.UpdateError as e:
        raise SendError("not_set_up" if str(e) == "not_found" else "offline") from e
    if not re.fullmatch(r"https://[a-z0-9.-]+\.workers\.dev", address):
        raise SendError("not_set_up")
    return address


def packed(run):
    """As the mailbox takes it. What is least needed goes first when it is too long."""
    run = {k: v for k, v in run.items() if k != "sent"}
    for without in (None, "numbers", "programs", "bursts"):
        run.pop(without, None)
        body = json.dumps(run, separators=(",", ":"), ensure_ascii=False).encode()
        if len(body) <= MOST_BYTES:
            break
    return body


def post(address, run, model):
    ca = next((c for c in update.CERTIFICATES if os.path.exists(c)), None)
    model = re.sub(r"[^ -~]", "", model or "")[:60] or "unknown"
    request = urllib.request.Request(f"{address}/report", packed(run), {
        "Content-Type": "application/json", "User-Agent": update.OURS.name, "X-Steamy-Model": model, "X-Steamy-Version": run["version"]})
    try:
        with urllib.request.urlopen(request, timeout=60, context=ssl.create_default_context(cafile=ca)):
            return
    except urllib.error.HTTPError as e:
        raise SendError({429: "slow_down", 503: "full"}.get(e.code, "offline" if e.code >= 500 else "failed")) from e
    except OSError as e:
        raise SendError("offline") from e


def readable(run, most=6):
    """All that is in it, for people: of long lists only the beginning, what matters most first."""
    first = ("note", "answers", "tests", "report", "summary", "columns", "rows")
    out = []

    def show(name, v, deep):
        pad = "  " * deep
        if isinstance(v, dict) and v:
            out.append(f"{pad}{name}:")
            for k, x in v.items():
                show(k, x, deep + 1)
        elif isinstance(v, list) and any(isinstance(x, (list, dict)) for x in v):
            out.append(f"{pad}{name}:")
            for x in v[:most]:
                out.append(f"{pad}  {json.dumps(x, ensure_ascii=False)[:300]}")
            if len(v) > most:
                out.append(f"{pad}  ... and {len(v) - most} more like these")
        else:
            out.append(f"{pad}{name}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}")
    for k in (*[k for k in first if k in run], *[k for k in run if k not in first and k != "sent"]):
        show(k, run[k], 0)
    return "\n".join(out)
