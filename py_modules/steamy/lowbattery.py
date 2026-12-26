"""The battery is about to run out: a window in the middle of the screen, the game standing
still until somebody has read it, and red lights.

The window belongs to the page. It says every two seconds that it is still open ("beat"), and
only that keeps the game waiting and the lights red. So if Steam or the page is gone, nothing stays
frozen. What was stopped is on disk before it is stopped, for the case that this app dies.

A game is paused as others do it (SDH-PauseGames): every process that belongs to it gets SIGSTOP,
and SIGCONT afterwards.
"""

import json
import os
import signal

from .handhelds import HIGH

# Glowy Lights reads this one: until when, by the clock that also runs during sleep, the stick lights flash.
BEACON = "/run/steamy-battery-warning"
SHINE_S = 5          # so long after the last word from here
LOST_S = 8           # without a beat the window is gone
AGAIN_S = 10         # nobody has shown it yet: ask again
SURE_S = 3           # one strange reading is no empty battery
BACK = 3             # percent above the level, then the next time counts anew
ROUNDS = 5           # a game can start more processes while it is being stopped


class Freezer:
    """Stops the games that Steam has started, and lets them go on."""

    def __init__(self, sys_, path, log=None, kill=os.kill):
        self.s, self.path, self.kill = sys_, path, kill
        self.log = log or (lambda msg: None)
        self.held = self._load()          # [[pid, when it was started], ...]

    def _load(self):
        try:
            with open(self.path) as f:
                return [[int(pid), str(born)] for pid, born in json.load(f)]
        except (OSError, ValueError, TypeError):
            return []

    def _save(self):
        try:
            if not self.held:
                if os.path.exists(self.path):
                    os.remove(self.path)
                return True
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w") as f:
                json.dump(self.held, f)
            os.replace(self.path + ".tmp", self.path)
            return True
        except OSError as e:
            self.log(f"could not save which game is paused: {e}")
            return False

    def _look(self, pid):
        """(state, parent, when it was started), or None. The name before that can hold anything."""
        fields = (self.s.read(f"/proc/{pid}/stat") or "").rpartition(")")[2].split()
        return (fields[0], int(fields[1]), fields[19]) if len(fields) > 19 else None

    def _processes(self):
        pids = [int(p.split("/")[2]) for p in self.s.glob("/proc/[0-9]*/stat")]
        return {pid: found for pid in pids if (found := self._look(pid))}

    def in_game_mode(self):
        """Only there does the window lie on top of a game."""
        return any((self.s.read(p) or "").startswith("gamescope") for p in self.s.glob("/proc/[0-9]*/comm"))

    def _games(self, there):
        """Everything below the program with which Steam starts a game, parents first. That program
        itself goes on, because Steam talks to it."""
        def starts_game(pid):
            words = (self.s.read(f"/proc/{pid}/cmdline") or "").split("\0")
            return os.path.basename(words[0]) == "reaper" and any(w.startswith("AppId=") for w in words)
        found = [pid for pid, (_, _, _) in there.items() if starts_game(pid)]
        below = {}
        for pid, (_, parent, _) in there.items():
            below.setdefault(parent, []).append(pid)
        out = []
        for pid in found:                 # grows while it is read
            for child in below.get(pid, ()):
                if child not in out:
                    out.append(child)
                    found.append(child)
        return out

    def hold(self):
        """True when a game stands still."""
        if not self.in_game_mode():
            return False
        for _ in range(ROUNDS):
            there = self._processes()
            ours = {pid for pid, _ in self.held}
            new = [pid for pid in self._games(there) if pid not in ours and there[pid][0] not in "TtZX"]
            if not new:
                break
            self.held += [[pid, there[pid][2]] for pid in new]
            if not self._save():
                self.held = self.held[:-len(new)]
                break
            for pid in new:
                self._send(pid, signal.SIGSTOP)
        return bool(self.held)

    def release(self):
        """Children first, so that nobody waits for one that still stands."""
        for pid, born in reversed(self.held):
            now = self._look(pid)
            if now and now[2] == born:    # otherwise the number belongs to something else by now
                self._send(pid, signal.SIGCONT)
        self.held = []
        self._save()

    def _send(self, pid, what):
        try:
            self.kill(pid, what)
        except OSError:
            pass                          # it has just ended


class RedButton:
    """The power button of a Legion Go is red in Performance mode, and nothing else in Linux can
    color it. So that mode it is, for as long as the window is open. It cannot flash: that would be
    a change of the power mode every second."""

    def __init__(self, sys_, path, power, log=None):
        self.s, self.path, self.power = sys_, path, power
        self.log = log or (lambda msg: None)

    @property
    def on(self):
        return os.path.exists(self.path)

    def light(self):
        """True when it was changed."""
        before, red = self.power.mode(), self.power.pick(HIGH)
        if self.on or not before or before == red or red not in self.power.modes() or self.power.rival:
            return False
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w") as f:
                json.dump({"mode": before, "rails": self.power.rails() if before == "custom" else None}, f)
        except OSError as e:
            self.log(f"could not save the power mode: {e}")
            return False
        if self.power.put_mode(red):
            return True
        self.back()
        return False

    def back(self):
        """What it was, unless somebody has chosen another mode in the meantime."""
        try:
            with open(self.path) as f:
                was = json.load(f)
        except (OSError, ValueError):
            was = None
        ok = True
        if was and self.power.mode() == self.power.pick(HIGH):
            ok = self.power.put_mode(was["mode"], was["rails"])
        if ok and self.on:
            os.remove(self.path)
        return ok


def shine(sys_, until):
    """Tells Glowy Lights to flash until then. None: no more."""
    path = sys_.root + BEACON
    try:
        if until is None:
            if os.path.exists(path):
                os.remove(path)
            return
        with open(path + ".tmp", "w") as f:
            f.write(f"{until:.1f}")
        os.replace(path + ".tmp", path)
    except OSError as e:
        sys_.log(f"the stick lights do not hear of the battery: {e}")


class LowBattery:
    """When to warn. `state`: None, "due" (the page should show it), "open" or "read"."""

    def __init__(self):
        self.state, self.number, self.trial = None, 0, False
        self.low_since = None
        self.asked_at = self.seen_at = -1e9

    def look(self, now, on, level, percent, plugged):
        """Once a second. "ask": the page should show it. "lost": the window is gone without an answer."""
        if self.state == "open":
            if now - self.seen_at < LOST_S:
                return None
            self.state, self.trial = None if self.trial else "due", False
            self.asked_at = now
            return "lost"
        if self.trial:
            if now - self.asked_at >= AGAIN_S:      # the page did not show it
                self.state, self.trial = None, False
            return None
        low = on and percent is not None and percent <= level and not plugged
        if not low:
            self.low_since = None
            if self.state == "due" or plugged or percent is not None and percent > level + BACK:
                self.state = None
            return None
        self.low_since = now if self.low_since is None else self.low_since
        if self.state == "read" or now - self.low_since < SURE_S or now - self.asked_at < AGAIN_S:
            return None
        self.state = "due"
        self.number += 1
        self.asked_at = now
        return "ask"

    def beat(self, now, number):
        """"new" the first time, "open" after that, None for a window that is over."""
        if number != self.number or self.state not in ("due", "open"):
            return None
        first, self.state, self.seen_at = self.state == "due", "open", now
        return "new" if first else "open"

    def try_out(self, now):
        self.state, self.trial, self.asked_at = "due", True, now
        self.number += 1

    def read(self, number):
        if number != self.number or self.state not in ("due", "open"):
            return False
        self.state, self.trial = None if self.trial else "read", False
        return True

    def woke(self):
        """Whoever takes it in hand next may not be the one who read it."""
        if self.state == "read":
            self.state, self.low_since = None, None

