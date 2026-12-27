"""The whole backend against the pretend device, on a fast clock."""

import asyncio
import time
import types

from fakes import FakeEC, legion_go, put
from handheld_sim import Kernel

import main

MODE = "/sys/class/platform-profile/platform-profile-0/profile"
real_sleep = asyncio.sleep


class World:
    """`code`: one of the handhelds in handheld_sim, which answer as their kernels do. Without
    it a plain Legion Go. `sim`: what is special about this one."""
    kernel = None

    def __init__(self, tmp_path, monkeypatch, product="83E1", mode="balanced", code=None, sim=(), **ec):
        self.root, self.now, self.ec = tmp_path / "root", 1000.0, FakeEC(**ec)
        if code:
            self.root.mkdir()
            self.kernel = Kernel(self.root, code, **dict(sim))
            self.sys = self.kernel.attach(main.hw.Sys(str(self.root), log=lambda text: None))
        else:
            self.sys = legion_go(self.root, product=product, mode=mode)
        for name, value in {"SETTINGS_DIR": tmp_path / "Steamy Power", "RUNTIME_DIR": tmp_path / "data/Steamy Power",
                            "DIR": tmp_path / "decky/plugins/Steamy Power"}.items():
            value.mkdir(parents=True, exist_ok=True)
            monkeypatch.setattr(main.decky, f"DECKY_PLUGIN_{name}", str(value))
        main.find_folders()
        monkeypatch.setattr(main.hw, "Sys", lambda log=None: self.sys)
        monkeypatch.setattr(main.hw, "EC", lambda log=None: self.ec)
        # A stand-in module: patching the real one would stop asyncio's own clock.
        clock = types.SimpleNamespace(monotonic=lambda: self.now, time=time.time, strftime=time.strftime)
        monkeypatch.setattr(main, "time", clock)
        self.switched_off = []
        monkeypatch.setattr(main.system, "switch_off", lambda: self.switched_off.append(self.now) or "poweroff")
        self.asleep = 0       # seconds, all sleeps together
        monkeypatch.setattr(main, "boottime", lambda: self.now + self.asleep)
        (tmp_path / "run").mkdir(exist_ok=True)
        monkeypatch.setitem(main.KidMode.__init__.__globals__, "RUN", str(tmp_path / "run"))
        monkeypatch.setattr(main.decky, "DECKY_USER_HOME", str(tmp_path))
        monkeypatch.setattr(main.system, "journal", lambda: ["a line"])
        monkeypatch.setattr(main.Plugin, "_shutting_down", staticmethod(lambda: False))
        self.counted = []     # the models that were counted, see counter.py
        monkeypatch.setattr(main.counter, "count", lambda model, version=None: self.counted.append((model, version) if version else model) or True)
        (self.root / "run").mkdir(exist_ok=True)
        self.signals = []
        monkeypatch.setattr(main.lowbattery.Freezer.__init__, "__defaults__", (None, self.signal))
        self.waiting = []

        async def sleep(seconds):
            if seconds < 0.5:
                return await real_sleep(0)
            fut = asyncio.get_running_loop().create_future()
            self.waiting.append(fut)
            await fut
        fake = type("A", (), {k: getattr(asyncio, k) for k in ("CancelledError", "get_running_loop", "to_thread", "gather", "Lock")})
        fake.sleep = staticmethod(sleep)
        monkeypatch.setattr(main, "asyncio", fake)

    def signal(self, pid, what):
        """What the kernel does with the pretend processes of `game`."""
        self.signals.append((pid, what.name))
        path = f"/proc/{pid}/stat"
        before, _, rest = self.sys.read(path).rpartition(") ")
        put(self.root, path, f"{before}) {'T' if what.name == 'SIGSTOP' else 'S'}{rest[1:]}")

    def process(self, pid, parent, name, *words, state="S", born=None):
        put(self.root, f"/proc/{pid}/comm", name)
        put(self.root, f"/proc/{pid}/cmdline", "\0".join(words or (name,)))
        put(self.root, f"/proc/{pid}/stat", f"{pid} ({name}) {state} {parent} " + "0 " * 17 + f"{born or pid * 10} 0 0")

    def game(self, state="S"):
        """A running game: 100 is Steam's starter, 101 to 103 belong to the game."""
        self.process(10, 1, "gamescope-wl")
        self.process(50, 1, "steam")
        self.process(100, 50, "reaper", "/home/deck/ubuntu12_32/reaper", "SteamLaunch", "AppId=570", "--", "game")
        self.process(101, 100, "pv) bwrap", state=state)
        self.process(102, 101, "wineserver", state=state)
        self.process(103, 101, "Game.exe", state=state)

    def loops(self):
        return 3 if self.plugin._diagnosing() else 2

    def resting(self):
        return sum(not f.done() for f in self.waiting)

    async def start(self):
        p = self.plugin = main.Plugin()
        await p._main()
        p.power.delay = 0
        await asyncio.to_thread(p.power.look)
        return p

    async def run(self, seconds):
        for _ in range(seconds):
            for _ in range(500):
                if self.resting() >= self.loops():
                    break
                await real_sleep(0.001)
            self.now += 1
            self.ec.step()
            waiting, self.waiting = self.waiting, []
            for f in waiting:
                if not f.done():
                    f.set_result(None)
            await real_sleep(0)
        for _ in range(500):
            if self.resting() >= self.loops():
                return
            await real_sleep(0.001)
