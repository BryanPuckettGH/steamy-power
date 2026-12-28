"""Only in test versions: what did cleaning the fan change?

Somebody runs the tests, cleans the fan and runs them again. Of each run this keeps the few numbers that
dust can change: how warm the same work made it, and how fast the fan turned meanwhile. Then it sets the
two runs side by side, but only when they can be compared.

A run is known by the time at which it ended, which its report holds anyway. So two reports can be put
together as one pair, and there is no number that stands for a device or a person.

How much two runs differ without any cleaning was never measured on a real handheld. LEAST_C and LEAST_FAN
are careful guesses, to be replaced once there are reports of people who ran it twice.
"""

import json
import os

TEST = "heat"                # see TESTS in lab.py: the same work, always in the same order
LEAST_W = 12                 # with less to do there is hardly any heat that dust could keep in
LAST_S = 10                  # seconds at the end of a stage that count
CUT_S = 3                    # the same for one that was cut short, because it got too hot
KEEP = 12
LEAST_STAGES = 2
ROOMS_C = 6                  # rooms further apart than this are not compared
WATTS = 0.12                 # so much may the real watts differ. Smaller differences are worked out
LEAST_C, LEAST_FAN = 3.0, 10 # degrees and percent. Less is chance
ROOM_PART = 1 / 3            # of the difference between the rooms: nobody reads a room exactly
NO_WATTS_C = 2               # more degrees where no sensor tells the watts
ABOUT_C = 1.5                # "as warm as before"


def mean(values):
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def celsius(f):
    return (f - 32) / 1.8


def short(run):
    """What is kept of a run, or None when it holds nothing to compare."""
    at = {c: i for i, c in enumerate(run["columns"])}
    ended = [t["ended"] for t in run.get("tests") or [] if t["test"] == TEST]
    answers = run.get("answers")
    if not ended or not answers:
        return None
    groups = []              # [(part, rows)], the last one is there also when it was not completed
    for r in run["rows"]:
        if r[at["test"]] != TEST:
            continue
        if not groups or groups[-1][0] != r[at["part"]]:
            groups.append((r[at["part"]], []))
        groups[-1][1].append(r)
    stages = {}
    for i, (part, rows) in enumerate(groups):
        target = rows[-1][at["target_w"]]
        if not target or target < LEAST_W:
            continue
        last = i == len(groups) - 1
        if last and ended[-1] not in ("finished", "hot"):
            continue
        cut = last and ended[-1] == "hot" or not last and groups[i + 1][0] == "cooling down"
        rows = rows[-(CUT_S if cut else LAST_S):]
        temp = mean([max((v for c in ("cpu_c", "gpu_c") if (v := r[at[c]]) is not None), default=None) for r in rows])
        if temp is None:
            continue
        watts, rpm = mean([r[at["apu_w"]] for r in rows]), mean([r[at["rpm"]] for r in rows])
        stages[part] = {"target": target, "fan": rows[-1][at["fan"]], "temp": round(temp, 1), "watts": watts and round(watts, 1),
                        "rpm": None if rpm is None else round(rpm), "cut": cut, "charger": rows[-1][at["charger"]]}
    if not stages:
        return None
    device = (run.get("report") or {}).get("device") or {}
    return {"at": run["at"], "version": run["version"], "cleaned": bool(answers.get("cleaned")), "bios": device.get("bios"),
            "answers": {k: v for k, v in answers.items() if k != "cleaned"}, "stages": stages}


def pairs(before, after):
    """[(stage before, stage after, degrees warmer now, percent the fan is faster now)] of what can be compared.
    The degrees are without what the room and a few tenths of a watt did."""
    rooms = [celsius(d["answers"]["room_f"]) for d in (before, after)]
    found = []
    for name, b in before["stages"].items():
        a = after["stages"].get(name)
        if a is None or a["cut"] and b["cut"] or b["charger"] != a["charger"] or b["fan"] != a["fan"]:
            continue
        rise = a["temp"] - rooms[1]
        if (a["watts"] is None) != (b["watts"] is None):
            continue
        if a["watts"]:
            if abs(a["watts"] - b["watts"]) > WATTS * b["watts"]:
                continue
            rise *= b["watts"] / a["watts"]
        faster = 100 * (a["rpm"] / b["rpm"] - 1) if a["rpm"] and b["rpm"] else None
        found.append((b, a, rise - (b["temp"] - rooms[0]), faster))
    return found


def same_heat(found):
    """How fast the fan has to turn now to keep the same work as cool as before, where the speed was chosen
    by the test: {"watts", "before", "now", "less"}. `less`: it was even cooler than that with the slowest."""
    for target in sorted({b["target"] for b, *_ in found}):
        group = [(a["rpm"], b["temp"] + more, b) for b, a, more, _ in found
                 if b["target"] == target and a["rpm"] and b["rpm"] and not a["cut"] and not b["cut"] and isinstance(b["fan"], (int, float))]
        group.sort(key=lambda g: g[0])       # the slowest first
        for rpm, temp, b in group[1:]:
            if temp >= b["temp"]:
                continue
            slower = [g for g in group if g[0] < rpm]
            if all(g[1] <= b["temp"] for g in slower):
                return {"watts": target, "before": b["rpm"], "now": slower[0][0], "less": True}
            for (r1, t1, _), (r2, t2, _) in zip(group, group[1:]):
                if t1 > b["temp"] >= t2:
                    return {"watts": target, "before": b["rpm"], "now": round(r1 + (r2 - r1) * (t1 - b["temp"]) / (t1 - t2)), "less": False}
    return None


def compare(before, after):
    """`why`: what makes them impossible to compare. Then there is no `verdict`."""
    b, a = before["answers"], after["answers"]
    warmer = celsius(a["room_f"]) - celsius(b["room_f"])
    why = [w for w, true in (("room", abs(warmer) > ROOMS_C), ("place", a["place"] != b["place"]), ("cover", a["cover"] != b["cover"])) if true]
    chargers = [{s["charger"] for s in d["stages"].values()} for d in (before, after)]
    if chargers[0].isdisjoint(chargers[1]):
        why.append("charger")
    found = pairs(before, after)
    if not why and len(found) < LEAST_STAGES:
        why.append("few")
    out = {"before": before["at"], "after": after["at"], "room_f": [b["room_f"], a["room_f"]], "why": why, "verdict": None,
           "bios": bool(before["bios"] and after["bios"] and before["bios"] != after["bios"]),
           "rows": [{"watts": x["target"], "fan": x["fan"] if isinstance(x["fan"], (int, float)) else None, "temp": [x["temp"], y["temp"]],
                     "rpm": [x["rpm"], y["rpm"]], "cut": [x["cut"], y["cut"]]} for x, y, *_ in found]}
    if why:
        return out
    more, faster = mean([f[2] for f in found]), mean([f[3] for f in found])
    least = LEAST_C + ROOM_PART * abs(warmer) + (NO_WATTS_C if found[0][0]["watts"] is None else 0)
    fan = faster or 0
    if more <= -least and fan < LEAST_FAN or fan <= -LEAST_FAN and more <= ABOUT_C:
        verdict = "better"
    elif more >= least and fan > -LEAST_FAN or fan >= LEAST_FAN and more >= -ABOUT_C:
        verdict = "worse"
    else:
        verdict = "same" if abs(more) < least and abs(fan) < LEAST_FAN else "unclear"
    return {**out, "verdict": verdict, "warmer": round(more, 1), "faster": None if faster is None else round(faster),
            "same_heat": same_heat(found) if verdict == "better" else None}


class Cleaned:
    """The runs that can be compared, the oldest first. They stay when their reports are sent."""

    def __init__(self, path, runs=()):
        self.path = path
        try:
            with open(path) as f:
                kept = json.load(f)
            self.kept = [d for d in kept if isinstance(d, dict) and d.get("stages") and d.get("answers")]
        except (OSError, ValueError, TypeError):
            # Test versions before this one kept the runs only.
            self.kept = [d for d in map(self._short, runs) if d]

    @staticmethod
    def _short(run):
        try:
            return short(run)
        except (KeyError, IndexError, TypeError, ValueError):       # written by an older test version
            return None

    @property
    def earlier(self):
        """When the last one was, or None."""
        return self.kept[-1]["at"] if self.kept else None

    def add(self, run):
        """True when it can be compared with others."""
        new = self._short(run)
        if new:
            self.kept = [*(d for d in self.kept if d["at"] != new["at"]), new][-KEEP:]
            self._save()
        return bool(new)

    def mark(self, yes):
        """Somebody chose wrong before the last run."""
        if len(self.kept) < 2:
            return False
        self.kept[-1]["cleaned"] = bool(yes)
        self._save()
        return True

    def result(self):
        """The last cleaning, or None."""
        i = next((i for i in range(len(self.kept) - 1, 0, -1) if self.kept[i]["cleaned"]), None)
        if i is None:
            return None
        first = None
        for before in reversed(self.kept[:i]):       # the newest that can be compared, but none from before another cleaning
            found = compare(before, self.kept[i])
            first = first or found
            if found["verdict"]:
                return found
            if before["cleaned"]:
                break
        return first

    def view(self):
        return {"earlier": self.earlier, "marked": self.kept[-1]["cleaned"] if len(self.kept) > 1 else None, "result": self.result()}

    def _save(self):
        try:
            with open(self.path + ".tmp", "w") as f:
                json.dump(self.kept, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(self.path + ".tmp", self.path)
        except OSError:
            pass
