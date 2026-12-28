"""Steamy Power: honest fan and power control for handhelds, made on the original Legion Go.

This file is the glue between Decky, the panel and py_modules/steamy. The fan
loop and the power loop are separate tasks, so slow TDP writes never delay the fan.

Derived in part from Legion of Fans, Copyright (c) 2026 marcodifatta, BSD-3-Clause.
"""

import asyncio
import copy
import dataclasses
import functools
import math
import os
import subprocess
import threading
import time
from collections import deque

import decky
from steamy import anyreport, batterytest, charging, cleaned, coolingtest, counter, devices, fantest, fantune, goodbye, handout, handhelds, hw, lab, lowbattery, rename, results, settings as cfg, streaming, system, update
from steamy.backups import Backups
from steamy.choices import EMPTY, SAVING, SOURCES, SWITCHES, Choices, easing, situation
from steamy.curvefan import SLOWEST, CurveFan
from steamy.diagnose import LOUD_RPM, START_C, Diagnosis, dump, static_findings
from steamy.fan import CUSTOM, GUARD_C, PRESETS, STEP_TEMPS, FanController, interp
from steamy.kidmode import KidMode
from steamy.power import CPU_MODES, GPU_MODES, PARTS, HeatCap, Power, nearest
from steamy.saver import EXTRAS, Saver

goodbye.patch()       # before anything else, so that _unload gets its turn whenever Decky stops us

NAME, OLD_NAME = update.OURS.name, update.OURS.old
SETTINGS = SETTINGS_ROOT = RUNTIME = None      # see find_folders
CHECK_EVERY_S = 5
CHECK_SELDOM_S = 60   # where the watts can fall back by themselves in the middle of a game
LOOK_S, LOOK_OPEN_S = 30, 2     # how often the watts are read, and how often while the panel is open
CHARGE = ("charge_limit", "charge_once", "charge_full")
UPDATING_S = 300      # Decky uninstalls the old version while it installs a new one
LOCKED_CHECK_S = 60   # in Kid Mode it never gives up for good, only slows down
TUG_LIMIT = 6         # corrections within a minute before we stop insisting
MAX_LOOP_ERRORS = 5
QUIET_RPM = 4500
WAKE_LOG_S = 180      # how long the fan is followed closely after waking up
MEASURED = "go1"      # the owner of this app has this one, and measured it from top to bottom
COUNT_FIRST_S, COUNT_AGAIN_S = 60, 3600       # when model and version are counted, and how often that is tried without internet
SETTLED_S = 60        # after a start or a wake-up SteamOS still sets modes by itself
GAME_SETTLED_S = 15   # the same after a game starts or stops, or the charger changes
SWITCH_S = 3          # a plug that wiggles does not switch back and forth
OVERRIDE_RETRY_S = 10    # pause between two attempts to switch the override off
OVERRIDE_TRIES = 6       # within ten minutes, then something else wants it on
DRAW_S = 90           # the battery's watts are averaged over this long, because games go up and down
NOTICE_S, NOTICE_SURE_S = 20, 60       # a charger is judged after so long, or when only the battery tells
NOTICE_HOLDS_S = 10   # and only if it stays like that
OUT_S = 5             # a charger that is gone this long is gone
CHARGE_S = 60         # for the charging speed. A Legion Go on the charger can switch between the two every few seconds
HEALTH_S = 60         # the battery's own numbers change over weeks
ONCE_S = 60           # unplugged this long, "charge to 100% once" is over. A plug may wiggle
LIMIT_LOST = 3        # percent above the charge limit and still charging: it is not kept
LIMIT_LOST_S, LIMIT_AGAIN_S = 180, 600      # for this long, and so long between two attempts
FULL_ENOUGH = 15      # percent below full. Up there a Deck lets its battery sink on the charger, on purpose
WEAK_POINTS = 3       # a Legion Go loses a point or two on the charger and gets them back. This is more
WEAK_S = 180          # or it goes down all this time without a break, and has lost at least one
STOPPED_HOT_C = 80    # a standing fan is fine on a cool device, never at this temperature
LOUDER_RPM = 800      # this much can be heard
OVER_S = 45           # this long clearly above the limit is no short burst any more
CALM_S = 4            # after a charger change or a wake-up some devices refuse new watts for a moment
STIR_S = 15           # after a wake-up, see _stir
FAN_CHOICES = {"control", "choice", "fan"}      # picking one of these says what the fan should do
BUSY = 95             # percent. The graphics chip works, so it should not rest
SLOW_W, SLOW_MHZ, SLOW_S = 8, 250, 45      # and at this few watts or this clock for so long, it is stuck
ENOUGH_W = 8          # with fewer, a slow graphics chip says nothing
DOWNLOADS_S = 10     # while SteamOS holds the watts for downloads, ask this often whether it is over
REPEAT_S = (1, 3, 6)  # and Lenovo's puts its own watts in again a little later, while the files still show ours


def find_folders():
    global SETTINGS, SETTINGS_ROOT, RUNTIME
    given = decky.DECKY_PLUGIN_SETTINGS_DIR
    SETTINGS_ROOT = os.path.dirname(given)
    SETTINGS = os.path.join(rename.folder(given, NAME, OLD_NAME), "settings.json")
    RUNTIME = rename.folder(decky.DECKY_PLUGIN_RUNTIME_DIR, NAME, OLD_NAME, move=True)


def decky_name():
    """The name Decky knows this copy by. It is the old one until Decky starts again."""
    return getattr(decky, "DECKY_PLUGIN_NAME", NAME)


def own_version():
    return getattr(decky, "DECKY_PLUGIN_VERSION", "?")


def others():
    """{key: True, False (off in Decky) or None (not installed)} for our other apps."""
    there = rename.installed(decky.DECKY_HOME)
    return {a.key: next((there[n] for n in a.names if n in there), None) for a in update.OTHERS}


def override_mark():
    return os.path.join(RUNTIME, "override-test")


def boottime():
    """Unlike monotonic time, this keeps counting during sleep."""
    clk = getattr(time, "CLOCK_BOOTTIME", None)
    return time.monotonic() if clk is None else time.clock_gettime(clk)


def setting(call):
    """For everything the panel can change: refused while Kid Mode is locked. The
    check is here and not on the screen, where it could be walked around."""
    @functools.wraps(call)
    async def guarded(self, *args, **kw):
        if self.kid.locked():
            return False
        self.kid.touch()
        return await call(self, *args, **kw)
    return guarded


class Plugin:
    ended = False                     # Decky stops this app
    waits = False                     # the same app still runs under its other name
    changing = None                   # the task that starts it over, see _start_over

    # ------------------------------------------------------------ start / stop
    async def _main(self):
        self.stopping = False
        root = os.path.dirname(decky.DECKY_PLUGIN_SETTINGS_DIR)
        self.waits = True
        await rename.alone(decky.DECKY_HOME, decky_name(), NAME, OLD_NAME,
                           [KidMode(root).path, os.path.join(root, devices.PICKED)])
        self.waits = False
        find_folders()
        self.log = system.History(os.path.join(RUNTIME, "history.jsonl"))
        self.diag = None
        self.diag_task = None         # the diagnosis of the 83E1, or the fan test of another one
        self.fan_test = None
        self.loud = None              # is the fan roaring on a cool device?
        self._loud_since = None
        self.woke_at = None
        self.wakes = deque(maxlen=3)  # (clock time, rows) for the last wake-ups
        self.before_sleep = {}        # the chip's memory, from the last half minute before it
        self._asleep = boottime() - time.monotonic()      # all the time it slept so far
        self.mode_change = None       # what last changed the power mode, for the panel
        self._stopped_since = None
        self.fan_stopped = None       # "broken" (the fan says so itself) or "hot", while it stands still
        self._auto_rpm = {}           # the slowest the maker's own fan turned: temperature // 5 -> RPM
        self._louder_since = None
        self.auto_quieter = False     # than the speeds somebody chose
        self._flow = deque(maxlen=DRAW_S)      # watts out of (below 0) or into the battery, one per second
        self._charge = deque(maxlen=CHARGE_S)      # the same since the charger went in, also when it goes up and down
        self._most_plugged = None     # the highest battery level since the charger went in
        self._health_seen = None      # (when, the battery's own numbers)
        self._deal, self._deal_fresh = "?", False       # what the USB-C port says, and whether that ever changed
        self._ac_seen = False
        self._in_since = self._out_since = None
        self._bad_since = self._told = None
        self.losing = False           # on the charger, and the battery goes down. No reason to feel safe
        self.eased = None             # fewer watts for a while: the name of the choice
        self.eased_for = None         # "charger" (a weak one is in) or "stream"
        self.stream = streaming.Stream()
        self._stream_at, self._stream_told = -1e9, False
        self._test_saved = -1e9
        self._off_at = None           # after a battery test with nobody there: when it switches off
        self._drains_since = None     # plugged in, and it goes down without a break
        self.weak_charger = False     # plugged in, and the battery still goes down
        self._once_plugged = False    # "charge to 100% once" has had a charger
        self._once_out = None         # and since when it has none any more
        self._limit_lost_since = None     # the battery charges on past the limit
        self._over_since = None
        self.limit_ignored = False    # the watts were accepted, but the chip uses more
        self.seen_watts = {}          # (mode, plugged in): what the device itself said, where it can
        self.update = {"latest": None, "at": None}   # newest version on GitHub
        self.out = ["glowy"]                         # our other apps that can be had already
        self.states = system.ChipStates(os.path.join(RUNTIME, "chip-states.json"))
        self.sys = hw.Sys(log=decky.logger.error)
        back = cfg.set_apart(SETTINGS, update.is_test(own_version()))
        self.settings = cfg.load(SETTINGS)
        if back:
            self._event("back_from_tests")
        self.info = system.device_info(self.sys)
        self.steamos_mode = system.steamos_default_mode(self.sys, self.info["model"])
        self.picked = devices.Picked(SETTINGS_ROOT, self.sys.read)
        self.pick = self.picked.get()
        self.device = devices.detect(self.sys.read, self.pick)
        self.hand = hand = handhelds.find(self.device, self.sys)
        self.supported = self.device["id"] is not None      # otherwise nothing is ever written
        # On any other model the memory window means something else: never touch it.
        self.ec = hw.EC(log=decky.logger.error) if self.info["model"] == hw.SUPPORTED_PRODUCT else None
        self.old_bios = self.ec is not None and hw.too_old(self.info["bios"])
        self.ec_ok = bool(self.ec and not self.old_bios and self.ec.available())
        self._mode, self._mode_since = None, 0
        self._set_fan()
        self.power = Power(self.sys, os.path.join(RUNTIME, "originals.json"), decky.logger.error, hand=hand)
        self.heat = HeatCap(self._event, hand.presets["middle"].watts[0] if hand.takes_watts else 15)
        self.kid = KidMode(SETTINGS_ROOT, boottime)
        self.updating_at = None
        self.backups = Backups(NAME, self.info["model"], decky.DECKY_USER_HOME, old=OLD_NAME)
        self._known_handheld()
        self.low = lowbattery.LowBattery()
        self.low_lock = asyncio.Lock()
        self.freezer = lowbattery.Freezer(self.sys, os.path.join(RUNTIME, "paused-game.json"), decky.logger.error)
        self.button = lowbattery.RedButton(self.sys, os.path.join(RUNTIME, "power-light.json"), self.power, decky.logger.error)
        await self._warning_over()      # what a crash may have left behind
        self.bt = batterytest.BatteryTest(self.sys, RUNTIME, decky.logger.error)
        self.ct = coolingtest.CoolingTest(RUNTIME, batterytest.Load(), decky.logger.error)
        self.tune, self._tune_work = fantune.FanTune(batterytest.Load()), 0
        self.recorder = results.Recorder(self.sys, os.path.join(RUNTIME, "last-test.json"))
        self.cleaned = cleaned.Cleaned(os.path.join(RUNTIME, "before-cleaning.json"), self.recorder.runs)
        self.sending, self.send_error, self._send_at = None, None, 0
        self.agreed = False                     # the results may go out by themselves
        self.lab = lab.Lab(self.tune.load)
        self.todo, self.done = deque(), []      # tests that are still to come, and how those before ended
        self._doing = False                     # the fan profile test runs as one of them
        self._lab_test, self._break_since, self._page_at, self._page, self._keeping = None, None, -1e9, 0, False
        self._tries, self.plan, self.answers, self._facts, self._saved_at, self._saved = {}, set(), None, None, 0, 0
        self.burst, self.drawn = lab.Burst(self.sys), []
        self.handout = handout.Handout(lambda: self.recorder.runs)
        self.saver = Saver(self.sys, os.path.join(RUNTIME, "battery-saver.json"), decky.logger.error)
        self.sensors, self.history = {}, deque(maxlen=300)
        self.rpm = None
        self.game = {"appid": None, "name": None}
        self.source = None            # which choices are in use: "battery", "charger" or "always"
        self.saving = False           # the battery is almost empty: SAVING is in use instead
        self.saving_stopped = False   # the person asked for the own choices back
        self.quiet_until = time.monotonic() + SETTLED_S   # mode changes before this are not the user's
        self.os_mode = None
        self.stats = self._new_stats()
        self.conflicts = []
        self.full_speed = None
        self.override_cleared = deque()  # when we switched it off by ourselves
        self.report_path = None
        self.power_status = "ok"      # ok, contested, failed
        self.corrections = deque()
        self.insist = True            # False once we stopped re-applying power values
        self.applied_tdp = None
        self._applied = None
        self._force = True
        self._calm_at = 0             # no new watts before this moment
        # Parts to put back as soon as that is allowed. At first all: Decky or a crash may
        # have ended this app too early, and other choices can be in use by now.
        self._give_back = set(PARTS)
        self._downloads, self._downloads_at = False, -1e9     # see _downloading
        self._stir_until = 0          # see _stir
        self.stays_slow = None        # since it slept: what frees it, "plug" or "nap"
        self._slow_since = None
        self._repeat = []             # when to write them once more, whatever the files say
        self._held = False            # the battery is low, and the maker holds the watts
        self._looked_at = self._asked_at = -1e9
        self.power.main_loop = threading.get_ident()
        self._mode_writes = 0
        self._ac = None
        self._switch_since = None
        self._hot_since, self._last_alert = None, -1e9
        self._count_at, self.counting = time.monotonic() + COUNT_FIRST_S, None
        self._event("started", version=own_version(), uptime=round(boottime()),
                    mode=self.power.mode(), awake=self.ec.system_state() if self.ec_ok else None, **self.info)
        if self.fan_ok:
            self.fan.startup()
        elif self.ec_ok:      # another handheld was picked by hand: clean up behind the Legion Go all the same
            FanController(self.ec, self._in_use_file(), self._event).startup()
        if self.ec_ok:
            Diagnosis.cleanup(self.ec, override_mark(), self._event)
        loop = asyncio.get_running_loop()
        self.tasks = [loop.create_task(self._fan_loop()), loop.create_task(self._power_loop())]

    @staticmethod
    def _in_use_file():
        return os.path.join(RUNTIME, "fan-in-use.json")

    def _set_fan(self):
        """The fan and the way to steer it. For some handhelds that is known. For others the
        fan test has to find it first, and `locked` says why it still has to."""
        hand, file, read = handhelds.find(self.device, self.sys), self._in_use_file(), self.sys.read
        proof, ways = self.settings["fan_proof"], fantest.ways(read)
        self.ways = () if self.device["by_hand"] else ways
        self.locked = fantest.valid(proof, read) if self.ways else None
        way = proof["way"] if self.ways and not self.locked else None

        def make(which):
            return fantest.make(which, self.sys, file, self._event, self.info["model"], proof, lambda: self._mode)
        for other in ways:
            if other != way:      # a crash or a failed test may have left something on
                make(other).startup()
        self.hand = hand = dataclasses.replace(hand, fan=way) if way else hand
        if way:
            self.fan = make(way)
            self.settings["fan_needs_custom"] = proof["custom"]
        elif hand.fan == "curve":
            self.fan = CurveFan(self.sys, hand.fan_hwmon, hand.fan_points, file, self._event)
        else:
            self.fan = FanController(self.ec, file, self._event)
        self.fan_ok = self._find_fan()

    def _known_handheld(self):
        """Choices made on another handheld may not suit this one, so then everything starts switched off."""
        s, now = self.settings, self.device["id"]
        if now is None or now == s["handheld"]:
            return
        if s["handheld"] is not None:
            for data in filter(None, s["sets"].values()):
                Choices(data, None, self.power.current_profile, self.hand.fan_follows).set_control("off")
            s.update(works=None, fan_needs_custom=False, tuned=None, tuned_on=False)
        s["handheld"] = now
        self._save()

    def _start_over(self):
        """As another handheld, the same way as after a restart: first everything is given back."""
        async def again():
            game = self.game
            await self._stop()
            await asyncio.gather(*self.tasks, return_exceptions=True)
            if not self.ended:
                await self._main()
                self.game = game
        if self.changing is None or self.changing.done():
            self.changing = asyncio.get_running_loop().create_task(again())
        return self.changing

    async def _unload(self):
        self.ended = True
        await self._stop()
        rename.settle(decky.DECKY_PLUGIN_DIR, decky.DECKY_HOME, NAME, OLD_NAME)

    async def _stop(self):
        """Decky allows five seconds. The fan goes first."""
        self.stopping = True
        for t in getattr(self, "tasks", []):
            t.cancel()
        await asyncio.sleep(0.05)     # Decky's word that this is an uninstall may still be on its way
        if not hasattr(self, "power"):
            return
        await self._warning_over()        # before anything else: a game must never stay frozen
        self.bt.end("interrupted")
        self.ct.end("interrupted")
        self.tune.end("interrupted")
        self.todo.clear()
        self.lab.end("interrupted")
        await self.handout.stop()
        if self.sending:
            self.sending.cancel()
        await self._stop_diagnosis()
        if self.fan_ok:
            self.fan.release()
        self.power.closed = True   # aborts a TDP write that is still in progress
        if not await self._downloading():     # otherwise the next start does it
            for part in PARTS:
                self.power.restore(part)
        self.saver.sync(())
        # At shutdown the charge limit must stay on, or the battery would charge
        # to 100 % while the device is off.
        if not self._shutting_down():
            self.power.restore("charge")
        decky.logger.info("Stopped; fan and power handed back")

    async def _uninstall(self):
        # Installing the app again is the way out for a forgotten PIN. An update must
        # not be one, but Decky calls this for an update too.
        if self.waits:           # the other copy of this app goes on
            return
        updating = getattr(self, "updating_at", None)
        if hasattr(self, "kid") and (updating is None or time.monotonic() - updating > UPDATING_S):
            self.kid.forget()
            if set(others().values()) == {None}:
                self.picked.put(None)
        await self._unload()
        self.power.restore("charge")

    @staticmethod
    def _shutting_down():
        try:
            r = subprocess.run(["systemctl", "is-system-running"], capture_output=True, text=True,
                               timeout=1, env={"PATH": "/usr/bin:/bin"})
            return r.stdout.strip() == "stopping"
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _event(self, code, **kw):
        self.log.add(time.time(), code, kw)
        decky.logger.info(f"{code} {kw}")

    def _save(self):
        cfg.save(SETTINGS, self.settings)

    # ------------------------------------------------------------ choices
    def _game_key(self):
        return str(self.game["appid"]) if self.settings["per_game"] and self.game["appid"] else None

    def _data(self, source):
        """One that was never changed follows the other one."""
        sets = self.settings["sets"]
        if source == "always":
            return sets[source] or EMPTY
        return sets[source] or sets[SOURCES[source == SOURCES[0]]] or EMPTY

    def _choices(self, data):
        return Choices(data, self._game_key(), self.power.current_profile, self.hand.fan_follows, self._has_tuned(),
                       self.settings["tuned_on"])

    def _for_now(self, data, tuned=True):
        """Instead of somebody's own choices. A test never uses the speeds made for this handheld, or
        one before and one after they were made could not be compared."""
        return Choices(data, None, self.power.current_profile, self.hand.fan_follows, tuned and self._has_tuned(),
                       self.settings["tuned_on"])

    def _has_tuned(self):
        return self.settings["tuned"] is not None and self.device["id"] in fantune.MODELS and self.hand.fan == "chip"

    @property
    def measuring(self):
        """One of the two tests that hold the fan and the power for some minutes."""
        return self.ct.running or self.tune.running or self.lab.running

    @property
    def now(self):
        """The choices in use."""
        if self.ct.running:
            return self._for_now({**easing(coolingtest.CHOICE), "sync_fan": False, "preset": CUSTOM, "steps": coolingtest.STEPS}, False)
        if self.lab.running and not self.lab.own:
            power = self.lab.stage["power"]
            choices = {**easing(power), "sync_fan": False} if power else dict(EMPTY)
            by_itself = self.lab.fan == lab.DEVICE
            return self._for_now({**choices, "fan_enabled": False} if by_itself else {**choices, "preset": CUSTOM, "steps": self.lab.steps()}, False)
        if self.tune.running:
            return self._for_now({**easing(fantune.CHOICE), "sync_fan": False, "preset": CUSTOM, "steps": self.tune.steps()}, False)
        if self.bt.running:
            return self._for_now(easing(batterytest.CHOICE), False)
        if self.saving:
            return self._for_now(SAVING)
        if self.eased:
            return self._for_now(easing(self.eased))
        return self._choices(self._data(self._which(None)))

    def _which(self, source):
        """The panel names the choices it shows. Without a name: those in use."""
        if self.settings["switch_by"] == "same":
            return "always"
        return source if source in SOURCES else self.source or "battery"

    async def _edit(self, source, what, change):
        """Changes the choices for one situation. If those are in use, the device follows."""
        if not self.supported:
            return False
        await self._stop_diagnosis()
        if self.bt.running:
            await self._end_test("changed")
        await self._end_measuring("changed")
        before, source = self.now, self._which(source)
        data = copy.deepcopy(self._data(source))
        if change(self._choices(data)) is False:
            return False
        self.settings["sets"][source] = data
        if self._data(source) is self._data(self._which(None)):
            self.eased = None         # somebody wants something else now
        if "tdp" in self.now.parts() - before.parts() and self.hand.fan == "chip":
            self.settings["fan_needs_custom"] = False   # try the matching light again
        self._save()
        self._event("picked", source=source, **what)
        if self._in_use(source):
            if self.fan_ok and FAN_CHOICES & set(what) and self.now.control() != "off" and not self.now.drives_fan():
                self.fan.end_other()
            await self._hand_over(before)
        return True

    def _in_use(self, source):
        return not self.saving and not self.eased and not self.bt.running and not self.measuring and self._data(source) is self._data(self._which(None))

    async def _hand_over(self, before):
        """After other choices came into use. `before` are the ones until now. Parts we
        no longer control go back to the device."""
        after = self.now
        self._force = True
        gone = before.parts() - after.parts()
        if self.fan_ok:
            if after.data == before.data or before.fan_part() != after.fan_part():   # picked again, or changed
                self.fan.reset(time.monotonic())
            if "fan" in gone:
                self.fan.release()
        self._give_back |= gone - {"fan"}
        await self._put_back()

    async def _put_back(self):
        """Returns the parts we no longer control to what they were."""
        self._give_back -= self.now.parts()
        if self._give_back and not await self._downloading():
            for part in tuple(self._give_back):
                self._give_back.discard(part)
                await asyncio.to_thread(self.power.restore, part)

    async def _downloading(self):
        """Steam Deck: while games download with the screen off, SteamOS holds few watts,
        stops Valve's fan program and lets the fan turn slowly. Decks froze when another
        app set more watts then. With the panel open the screen is on, so it is not that."""
        now = time.monotonic()
        if not self.hand.download_watts or now - self._asked_at < 5:
            return False
        if not self._downloads or now - self._downloads_at >= DOWNLOADS_S:
            on = await asyncio.to_thread(self._ask_downloads)
            if on != self._downloads:
                self._event("downloads_hold", on=on)
            self._downloads, self._downloads_at = on, now
        return self._downloads

    def _ask_downloads(self):
        low = self.hand.download_watts
        if self.power.steady() != low:
            return False
        count = system.downloads(decky.DECKY_USER_HOME)
        return self.power.asked != low if count is None else count > 0

    def _power_target(self, prof):
        """Adds what the power choice stands for: a mode of the device, or watts."""
        choice = self._row(self.now)
        preset = self.hand.presets.get(choice)
        if choice == "full":
            prof["tdp"] = self.power.top()
        elif preset and (not preset.modes or self.settings["fan_needs_custom"] and self.power.takes_watts()):
            prof["tdp"] = preset.watts[0]
        elif preset:
            prof["mode"] = self.power.pick(preset.modes)
            if preset.write:
                prof["watts"] = preset.watts

    def _enabled(self, part):
        return (self.supported and not self.stopping and part in self.now.parts()
                and (part != "tdp" or bool(self.hand.presets)))

    def _find_fan(self):
        return self.ec_ok if self.hand.fan == "chip" else self.hand.fan is not None and self.fan.available()

    # ------------------------------------------------------------ fan loop
    def _want(self, now, temp, watts):
        choices = self.now
        if not (self.fan_ok and choices.drives_fan()):
            return None
        choice = choices.fan()
        steps = choices["steps"] if choice == CUSTOM else self._speeds(choice)
        if self.fan.whole_curve:
            return steps
        return 100 if temp is None else interp(steps, temp)

    def _speeds(self, choice):
        if choice == fantune.TUNED:
            return self.settings["tuned"]["steps"]
        return {**PRESETS, **getattr(self.fan, "presets", {})}[choice]

    async def _fan_loop(self):
        errors, last_scan = 0, -1e9
        while True:
            try:
                now = time.monotonic()
                self.sensors = s = hw.read_sensors(self.sys)
                self.rpm = self.ec.rpm() if self.ec_ok else None if self.ec else hw.fan_rpm(self.sys)
                full = self.ec.full_speed() if self.ec_ok else None
                if full != self.full_speed:
                    self.full_speed = full
                    self._event("full_speed_override", on=full)
                temp = s["control_temp"]
                self._keep_override_off(now, temp)
                self._note_mode(now)
                await self._watch_battery(now, s["ac_online"], s["battery_pct"])
                await self._watch_low_battery(now, s["ac_online"] and not self.losing, s["battery_pct"])
                await self._watch_charger(s)
                await self._watch_weak(now, s)
                await self._watch_stream(now, s)
                await self._watch_test(now, s)
                await self._watch_off(now, s)
                await self._watch_cooling(now, s)
                await self._watch_tune(now, s)
                await self._watch_lab(now, s)
                self._record(now, s)
                self._watch_sending(now)
                await self._watch_once(now, s)
                await self._watch_charge_limit(now, s)
                self._watch_noise(now, temp, s)
                self._watch_wake(now, temp)
                await self._watch_slow(now, s)
                await self._watch_stopped(now, temp)
                if self.fan_ok and not self._diagnosing() and not self.button.on:
                    gave_up, driving = self.fan.gave_up, self.fan.driving
                    if self.fan.whole_curve and self._mode_writes != self.power.mode_writes:
                        self._mode_writes = self.power.mode_writes
                        self.fan.mode_written()
                    if self.fan.whole_curve:
                        self.fan.calms = self.hand.roars and self.now.control() != "off"
                    self.fan.tick(now, self._want(now, temp, s["apu_w"]), temp, self.rpm)
                    if self.fan.whole_curve and self.fan.calmed:
                        (worked, before, rpm), self.fan.calmed = self.fan.calmed, None
                        await decky.emit("fan_calmed", worked, before, rpm)
                    if self.fan.whole_curve and driving and not self.fan.driving:
                        self._force = True      # giving the fan back also resets the watts there
                    if self.fan.gave_up == "mismatch" and not gave_up and self._use_custom_instead(now):
                        pass
                    elif self.fan.gave_up and not gave_up:
                        await decky.emit("fan_gave_up", self.fan.gave_up)
                        self._count_stop()
                self._compare_fans(now, temp)
                self.history.append((now, temp, self.rpm, self.fan.requested, s["apu_w"]))
                self._update_stats(temp, s["apu_w"])
                await self._alert(now, temp)
                self._watch_limit(now, s["apu_w"])
                if now - last_scan >= 30:
                    last_scan = now
                    if self.hand.unfit and not handhelds.find(self.device, self.sys).unfit:
                        self._start_over()                       # the drivers were loaded late
                    if not self.fan_ok and self._find_fan():     # its driver was loaded late
                        self.fan_ok = True
                        self.fan.startup()
                    self.conflicts = system.conflicts(self.sys, decky.DECKY_HOME)
                    self.power.rival = any("power" in c["controls"] for c in self.conflicts)
                    # Steam no longer says when it goes to sleep, so keep one from shortly before.
                    if self.ec_ok and boottime() - now - self._asleep < 1:
                        self.before_sleep = self.ec.snapshot()
                    if self.os_mode is None:
                        self.os_mode = await asyncio.to_thread(hw.controller_os_mode, self.sys)
                errors = 0
            except asyncio.CancelledError:
                raise
            except Exception as e:   # whatever happened, the firmware gets the fan back
                errors += 1
                decky.logger.exception("fan loop error")
                self._event("error", where="fan", error=f"{type(e).__name__}: {e}")
                if self.fan_ok:
                    self.fan.release()
                    if errors >= MAX_LOOP_ERRORS and not self.fan.gave_up:
                        self.fan.give_up("error")
            await asyncio.sleep(1)

    def _count_stop(self):
        """A fan that passed the test and then does not follow, twice in a day: the test has to be
        passed again. Until then the handheld runs it."""
        if self.ways and not self.locked and self.fan.gave_up == "mismatch":
            stops = self.settings["fan_proof"]["stops"]
            self.settings["fan_proof"]["stops"] = [*stops, time.time()][-fantest.STOPS_IN_A_DAY:]
            self._save()
            if fantest.valid(self.settings["fan_proof"], self.sys.read):
                self.fan.release()
                self._set_fan()

    def _use_custom_instead(self, now):
        """Some units are said to follow a fan table only in Custom mode. If this is
        one, keep the quiet fan and Lenovo's watts for the chosen mode, and give up
        only the color of the light."""
        s = self.settings
        if self.hand.fan != "chip" or self.now["power_owner"] != "app" or s["fan_needs_custom"] or (
                self.full_speed or self._mode == "custom" or not self.power.takes_watts()):
            return False
        s["fan_needs_custom"] = True
        self._save()
        self._event("fan_needs_custom", mode=self._mode, rpm=self.rpm)
        self.fan.reset(now)
        self._force = True
        return True

    def _keep_override_off(self, now, temp):
        """Only when asked to. On a hot device the override may be there for a reason."""
        if not (self.full_speed and self.settings["keep_override_off"]) or self._diagnosing():
            return
        done = self.override_cleared
        while done and now - done[0] > 600:
            done.popleft()
        if temp is None or temp >= STOPPED_HOT_C or len(done) >= OVERRIDE_TRIES or (
                done and now - done[-1] < OVERRIDE_RETRY_S):
            return
        done.append(now)
        self.ec.set_full_speed(False)
        self.full_speed = self.ec.full_speed()
        self._event("override_came_back", temp=temp, now=self.full_speed, attempt=len(done), mode=self._mode,
                    since_wake=None if self.woke_at is None else round(now - self.woke_at), uptime=round(boottime()))
        if not self.full_speed:
            self.fan.reset(now)   # the fan needs time to slow down

    def _note_mode(self, now):
        mode = None if self.power.busy else self.power.mode()
        if not mode:
            return      # in the middle of a change: the next look sees the result
        if mode != self._mode:
            if self._mode is not None:
                ours = mode == self.power.mode_we_set
                self.power.mode_we_set = None
                self.mode_change = {"was": self._mode, "at": now, "by_plugin": ours}
                self._event("mode_changed", was=self._mode, now=mode, by="this plugin" if ours else "something else",
                            rpm=self.rpm)
                if not ours:
                    self._follow_button(now, self._mode, mode)
            self._mode, self._mode_since = mode, now

    def _follow_button(self, now, was, mode):
        """The Legion button + Y, and Steam's performance menu, step through Lenovo's
        modes. While power is ours, take that as picking the matching choice."""
        if not self._enabled("tdp") or self._diagnosing() or now < self.quiet_until:
            return
        fits = [c for c, p in self.hand.presets.items() if mode in p.modes and mode != "custom"]
        choice = fits[0] if len(fits) == 1 else None
        if self.hand.cycles and mode == "custom" and was == "performance":
            choice = "full"      # the firmware's fourth step
        if self.settings["fan_needs_custom"] and was == "custom" and mode == "low-power":
            steps = ("indie", "middle", "aaa", "full")   # we are always in Custom, so count along
            now_at = self.now.power()
            choice = steps[(steps.index(now_at) + 1) % 4] if now_at in steps else "indie"
        if choice is None or choice == self.now.power():
            return
        if self.kid.locked():
            self._force = True        # the button changes a setting too: undo it
            self._event("button_locked", mode=mode)
            return
        if self.eased:
            self._ease(None)          # and so is this
        if self.saving:
            self._stop_saving()       # pressing the button is asking for more power
        source = self._which(None)
        data = copy.deepcopy(self._data(source))
        self._choices(data).choose_power(choice)
        self.settings["sets"][source] = data
        self._save()
        self.fan.reset(now)
        self._force = True
        self._event("followed_button", choice=choice)
        asyncio.get_running_loop().create_task(decky.emit("mode_followed", choice))

    async def _watch_battery(self, now, plugged, percent):
        """Switches to other choices with the charger and the battery level."""
        if self.source is not None and plugged != self._ac:
            self._event("charger", connected=plugged, battery=percent)
            self.quiet_until = max(self.quiet_until, now + GAME_SETTLED_S)   # SteamOS may react too
            self._something_happened(now)
            self.stays_slow = None
        self._ac = plugged
        if self._diagnosing():
            return
        source, saving = situation((self.source, self.saving or self.saving_stopped), self.settings, plugged, percent)
        if not saving:
            self.saving_stopped = False
        saving = saving and not self.saving_stopped and not self.bt.running and not self.measuring
        if (source, saving) == (self.source, self.saving):
            self._switch_since = None
            return
        self._switch_since = self._switch_since or now
        if self.source is not None and now - self._switch_since < SWITCH_S:
            return
        self._switch_since = None
        self._switch(source, saving, percent)

    async def _watch_low_battery(self, now, plugged, percent):
        """The window in the middle of the screen, see lowbattery.py."""
        s = self.settings
        news = self.low.look(now, s["battery_warning"] and not self.bt.running and self._off_at is None, s["battery_warning_level"], percent, plugged)
        if news == "ask":
            self._event("battery_warning", battery=percent)
            await decky.emit("battery_empty", percent, self.low.number)
        elif news == "lost":
            self._event("battery_warning_lost")
            async with self.low_lock:
                await self._warning_over()
        elif self.low.state == "open":
            lowbattery.shine(self.sys, None if plugged and not self.low.trial else boottime() + lowbattery.SHINE_S)

    async def _warning_over(self):
        """The game goes on, and all lights are what they were."""
        lowbattery.shine(self.sys, None)
        await asyncio.to_thread(self.freezer.release)
        if self.button.on:
            ok = await asyncio.to_thread(self.button.back)
            self._event("power_light", red=False, ok=ok)
            if hasattr(self, "_force"):
                self.fan.reset(time.monotonic())
                self._force = True

    async def _warning_begins(self, covers):
        held = covers and self.settings["battery_warning_pause"] and await asyncio.to_thread(self.freezer.hold)
        lowbattery.shine(self.sys, boottime() + lowbattery.SHINE_S)
        # Performance mode takes more power, so not while a game goes on. Only where it was tried by us.
        red = self.device["id"] == "go1" and not self._diagnosing() and (held or not self.game["appid"])
        if red and self.fan_ok:
            self.fan.release()          # our speeds may count in Custom mode only
        if red and not await asyncio.to_thread(self.button.light):
            red = False
            self._force = True
        self._event("battery_warning_open", paused=held, red=red)

    async def warning_beat(self, number: int, covers: bool = True):
        """The window is open. `covers`: it lies on top of the game, so the game may stand still."""
        async with self.low_lock:
            how = self.low.beat(time.monotonic(), number)
            if how == "new":
                await self._warning_begins(covers)
        s = self.sensors
        return how and {"percent": s.get("battery_pct"), "plugged": bool(s.get("ac_online")) and not self.losing,
                        "weak": self._connected() and (self.losing or not s.get("ac_online")), "paused": bool(self.freezer.held)}

    async def warning_read(self, number: int):
        """Somebody pressed the button in it. Works with Kid Mode too: it is meant for the kids."""
        async with self.low_lock:
            if not self.low.read(number):
                return False
            await self._warning_over()
        self._event("battery_warning_read")
        return True

    @setting
    async def try_warning(self):
        """Everything as it will be, at any battery level."""
        if self.low.state in ("due", "open"):
            return False
        self.low.try_out(time.monotonic())
        await decky.emit("battery_empty", self.sensors.get("battery_pct"), self.low.number)
        return True

    async def _watch_charger(self, s):
        """How fast the battery empties, and whether the charger gives enough."""
        flow, percent = s["battery_w"], s["battery_pct"]
        if flow is None or self._flow and (flow < 0) != (self._flow[-1] < 0):
            self._flow.clear()
        if flow is not None:
            self._flow.append(flow)
        if not s["ac_online"] or percent is None:
            self._most_plugged, self.weak_charger, self._drains_since = None, False, None
            return
        average = self._average_flow()
        if average is not None and average >= 0:      # it charges, so start counting again
            self._most_plugged, self.weak_charger = percent, False
        self._most_plugged = max(self._most_plugged or 0, percent)
        now, lost = time.monotonic(), self._most_plugged - percent
        self._drains_since = (self._drains_since or now) if average is not None and average < -2 else None
        for_long = self._drains_since is not None and now - self._drains_since >= WEAK_S
        if (not self.weak_charger and (lost >= WEAK_POINTS or lost >= 1 and for_long)
                and average is not None and average < -2 and percent < self.power.charge_stops_at() - FULL_ENOUGH):
            self.weak_charger = True
            self._event("weak_charger", battery=percent, watts=average, promised=(charging.deal(self.sys) or {}).get("watts"))
            await decky.emit("weak_charger", percent)

    async def _watch_once(self, now, s):
        """The charge limit comes back by itself: when the battery is full, or unplugged again."""
        if not self.settings["charge_once"]:
            self._once_plugged, self._once_out = False, None
            return
        plugged, percent = s["ac_online"], s["battery_pct"] or 0
        self._once_plugged = self._once_plugged or plugged
        self._once_out = None if plugged or not self._once_plugged else self._once_out or now
        full = percent >= 100 or percent >= 95 and (s["battery_status"] == "Full" or not plugged)
        if full or self._once_out is not None and now - self._once_out >= ONCE_S:
            self.settings["charge_once"] = False      # _power_loop writes the limit within a minute
            self._save()
            self._event("charge_once_over", battery=percent, full=full)
            if full:
                await decky.emit("charged_once")

    async def _watch_charge_limit(self, now, s):
        """Owners saw their battery fill up although the file still said 80. "Not charging" above
        the limit is fine, that is what a limit does. Not tried on a real one."""
        if not (self.supported and self.settings["charge_limit"] and not self.settings["charge_once"]
                and s["battery_status"] == "Charging"
                and (s["battery_pct"] or 0) >= self.power.charge_stops_at() + LIMIT_LOST):
            self._limit_lost_since = None
            return
        self._limit_lost_since = self._limit_lost_since or now
        if now - self._limit_lost_since >= LIMIT_LOST_S:
            self._limit_lost_since = now + LIMIT_AGAIN_S - LIMIT_LOST_S
            self._event("charge_limit_again", battery=s["battery_pct"])
            await asyncio.to_thread(self.power.limit_charge, again=True)

    def _average_flow(self):
        return round(sum(self._flow) / len(self._flow), 1) if len(self._flow) >= 15 else None

    # ------------------------------------------------------------ battery test
    async def _watch_test(self, now, s):
        """See batterytest.py. The page does the rest: the window, and Steam's timers for the screen."""
        if self.bt.state is None:
            return
        before = self.now
        # The other clock stands still while it sleeps.
        news = self.bt.look(boottime(), s, bool(self.game["appid"]), tuple(self._health()[k] for k in ("new_wh", "volts")))
        if self.bt.running and now - self._test_saved >= batterytest.SAVE_S:
            self._test_saved = now
            await asyncio.to_thread(self.bt.save)
        if news:
            await self._test_news(news, before)

    async def _test_news(self, news, before):
        last = self.bt.results[-1] if self.bt.results and news not in ("full", "running") else {}
        self._event("battery_test", now=news, **{k: v for k, v in last.items() if k not in ("rows", "at", "reason")})
        if news == "running":
            self.eased = None
        if news == "finished":        # the only way to get here with an almost empty battery
            self._off_at = time.monotonic() + batterytest.OFF_S
        if news != "full":
            # Not awaited: handing back the power is slow, and this can be the fan loop.
            self.tasks.append(asyncio.get_running_loop().create_task(self._hand_over(before)))
            self.tasks.append(asyncio.get_running_loop().create_task(asyncio.to_thread(self._hold_charge)))
        await decky.emit("battery_test", news)

    async def _watch_off(self, now, s):
        """The test is over and saved. With nobody there the battery would run dead, so it switches off."""
        if self._off_at is None:
            return
        if s["ac_online"] or self.game["appid"]:
            self._off_at = None
        elif now >= self._off_at:
            self._event("switches_off", battery=s["battery_pct"])
            how = await asyncio.to_thread(system.switch_off)
            self._event("switched_off", how=how or "refused")
            self._off_at = None

    async def keep_on(self):
        """Somebody is there."""
        self._off_at = None
        return True

    async def battery_test_seen(self):
        await asyncio.to_thread(self.bt.seen)
        return True

    async def _end_test(self, why):
        before = self.now
        self.bt.end(why)
        await self._test_news(why, before)

    def _test_stops(self):
        """Why it cannot start here and now, or None."""
        s = self.sensors
        if not self.supported or s.get("battery_w") is None or s.get("battery_pct") is None:
            return "unreadable"
        return "busy" if self._diagnosing() or self.bt.state or self.measuring else None

    @setting
    async def prepare_battery_test(self):
        """Charges it to 100%, also past a charge limit. "started", or why not."""
        why = self._test_stops()
        if why:
            return why
        self._off_at = None
        self.bt.begin(boottime())
        self._event("battery_test", now="waiting", battery=self.sensors["battery_pct"])
        await asyncio.to_thread(self._hold_charge)
        return "started"

    @setting
    async def start_battery_test(self):
        """Start was pressed. "started", or why not."""
        if self.game["appid"]:
            return "game"
        return "started" if self.bt.start() else "notFull"

    def _battery_view(self):
        view, can = self.bt.view(), self._abilities()
        if view["run"]:
            fan = self.fan.view()["status"] if can["fan"] and self.now.fan() else "gave_up"
            view["run"]["set"].update(
                fan=None if fan in ("gave_up", "write_failed") else fan not in ("off", "settling", "recovering"),
                power=self.power_status == "ok" and not self._force if can["power"] else None)
        return {**view, "blocked": self._test_stops(),
                "off_s": None if self._off_at is None else max(0, round(self._off_at - time.monotonic()))}

    async def stop_battery_test(self):
        """Also with Kid Mode: pulling in the charger ends it too."""
        if self.bt.state:
            await self._end_test("cancelled")
        return True

    async def battery_test_timers(self, timers=None, keep=False):
        """For the page: whether the screen has to stay on, and what Steam's timers were before.
        With `keep` it hands them over first."""
        if keep:
            clean = timers and {str(k): int(v) for k, v in timers.items() if isinstance(v, int) and v > 0}
            await asyncio.to_thread(self.bt.keep_timers, clean or None)
            self._event("screen_timers", **(clean or {"back": True}))
        return {"awake": self.bt.running or self._testing() or self.measuring, "timers": self.bt.timers}

    # ------------------------------------------------------------ cooling test
    def _can_cool(self):
        """Whether this handheld can take the test at all, see coolingtest.py."""
        return (self.supported and self.device["id"] in coolingtest.MODELS and self.fan_ok and self.power.takes_watts()
                and self.rpm is not None and self.sensors.get("apu_w") is not None)

    async def _watch_cooling(self, now, s):
        if not self.ct.running:
            return
        before = self.now
        news = self.ct.look(now, s, self.rpm, bool(self.game["appid"]), self.fan.gave_up is not None)
        if news:
            await self._cooling_news(news, before)

    async def _cooling_news(self, news, before):
        found = self.ct.results[-1] if not self.ct.running and self.ct.last["result"] else {}
        self._event("cooling_test", now=news, **{k: v for k, v in found.items() if k not in ("at", "reason")})
        if not self.ct.running:
            self._measured(before)
        await decky.emit("cooling_test", news)

    def _measured(self, before):
        """One of the two tests is over: the own choices are in use again."""
        if self.settings["fan_needs_custom"] != self._needed_custom:      # found out in a mode the owner may never use
            self.settings["fan_needs_custom"] = self._needed_custom
            self._save()
        # Not awaited: handing back the power is slow, and this can be the fan loop.
        self.tasks.append(asyncio.get_running_loop().create_task(self._hand_over(before)))

    async def _end_measuring(self, why):
        before = self.now
        if self.todo:
            self.todo.clear()
            if not self.measuring:      # in the break between two tests
                self._ended("break", why)
                await decky.emit("lab", why)
        if self.lab.running:
            await self._lab_news(self.lab.end(why), before)
        if self.ct.running:
            await self._cooling_news(self.ct.end(why), before)
        if self.tune.running:
            await self._tune_news(self.tune.end(why), before)

    @setting
    async def start_cooling_test(self):
        """"started", or why not."""
        if not self._can_cool():
            return "unavailable"
        if self._diagnosing() or self.bt.state or self.measuring:
            return "busy"
        if not all(coolingtest.ready(self.sensors, self.game["appid"]).values()):
            return "not_ready"
        before, self._needed_custom = self.now, self.settings["fan_needs_custom"]
        self._off_at = None
        self.ct.begin(time.monotonic())
        self._event("cooling_test", now="started")
        await decky.emit("cooling_test", "started")
        await self._hand_over(before)
        return "started"

    async def stop_cooling_test(self):
        """Also with Kid Mode, like the battery test."""
        if self.ct.running:
            await self._end_measuring("cancelled")
        return True

    @setting
    async def cooling_cleaned(self, yes: bool):
        return self.ct.cleaned(yes)

    def _cooling_view(self):
        """None where there is no such test."""
        if not self._can_cool() and not self.ct.running:
            return None
        return {**self.ct.view(time.monotonic()), "ready": coolingtest.ready(self.sensors, self.game["appid"]),
                "busy": bool(self._diagnosing() or self.bt.state or self.tune.running)}

    # ------------------------------------------------------------ fan speeds made for this handheld
    def _can_tune(self):
        return (self.supported and self.device["id"] in fantune.MODELS and self.hand.fan == "chip" and self.fan_ok
                and self.power.takes_watts() and self.rpm is not None and self.sensors.get("apu_w") is not None)

    def _watts_lately(self):
        """One look says little: the number jumps from second to second."""
        seen = [w for at, *_, w in self.history if w is not None and time.monotonic() - at <= fantune.BEFORE_S]
        return round(fantune.mean(seen), 1) if seen else None

    def _record(self, now, s):
        if not (update.is_test(own_version()) or self.agreed and (self._testing() or self.recorder.on)):
            return              # only what somebody agreed to. Looking at every program costs watts too
        try:
            part = self.tune.view(now)["part"] if self.tune.running else None
            what = {"page": self._page if now - self._page_at < 3 else 0, "work": round(self.lab.load.share, 3)}
            if self.lab.running:
                what.update(test=self.lab.test, part=self.lab.part, target_w=self.lab.target, fan=self.lab.fan)
            elif part:
                what.update(test=lab.PROFILE, part=part, target_w=self.tune.target and round(self.tune.target, 1), fan=self.tune.fan)
            over = self.recorder.look(now, s, what, self.rpm, self._testing())
            goes_on = self.recorder.on and (now - self._saved_at >= results.SAVE_S or len(self.done) != self._saved)
            if over or goes_on and not self._keeping:
                self._keeping, self._saved_at, self._saved = True, now, len(self.done)
                self.tasks.append(asyncio.get_running_loop().create_task(self._keep_run(over)))
        except Exception:       # only for finding out more: it must never reach the fan
            decky.logger.exception("recording failed")

    def _testing(self):
        return self.lab.running or self.tune.running or bool(self.todo)

    async def _keep_run(self, over):
        try:
            before = self._facts or {}
            facts = {**await self._report_data(), "power before the tests": before.get("power"), "more about it": before.get("more about it")} if over else before
            self.recorder.keep({
                "version": own_version(), "ended": "running" if not over else self.done[-1]["ended"] if self.done else self.tune.last,
                "tests": list(self.done), "left": self._tests_left(), "bursts": self.burst.found, "graphics": self.drawn, "report": facts,
                "events": self._events()[-200:], "answers": self.answers, "agreed": self.agreed,
                "complete": over and not any(d["ended"] in lab.STOPS for d in self.done)}, over)
            if over:
                if self.agreed:
                    self._send_at = 0
                await decky.emit("diagnostic", "finished" if self.recorder.last["complete"] else self.recorder.last["ended"])
            if over and self.cleaned.add(self.recorder.last):
                self._compare_last()
        except Exception:
            decky.logger.exception("the recording could not be kept")
        finally:
            self._keeping = False

    def _compare_last(self):
        """The report of a run after cleaning says which one it belongs to, and what came out."""
        run, found = self.recorder.last, self.cleaned.result()
        run["compared"] = found if found and found["after"] == run["at"] else None
        self.recorder.save()

    @setting
    async def mark_cleaned(self, yes: bool):
        """For somebody who chose wrong before the last test."""
        run = self.recorder.last
        if self._testing() or self.recorder.on or self._keeping or not self.cleaned.mark(yes):
            return False
        if run and run["at"] == self.cleaned.earlier:
            run["answers"] = {**run["answers"], "cleaned": bool(yes)}
            run["sent"] = False      # what was sent is wrong now
            self._compare_last()
        return True

    def _tests_left(self):
        done = {test for test, why in {d["test"]: d["ended"] for d in self.done}.items() if why not in lab.STOPS + lab.AGAIN}
        return [t for t in lab.ORDER if t in self.plan and t not in done]

    def _lab_tests(self):
        """({test: its stages}, their order) for this handheld."""
        fan = self._can_tune()
        tests = lab.tests_for(fan, self.supported and self.power.works())
        return tests, lab.order(tests, fan)

    # ------------------------------------------------------------ the tests of a test version
    async def _watch_lab(self, now, s):
        """One test after the other, with a break to cool down. A fault in one of them is no reason to
        stop the others, and must never reach the fan."""
        try:
            await self._lab_look(now, s)
        except Exception as e:
            decky.logger.exception("a test failed")
            self._event("lab", error=f"{type(e).__name__}: {e}")
            before = self.now
            if self.lab.running:
                await self._lab_news(self.lab.end("error"), before)

    async def _lab_look(self, now, s):
        before = self.now
        if self.lab.running:
            news = self.lab.look(now, s, bool(self.game["appid"]), self.fan.gave_up is not None)
            if news:
                await self._lab_news(news, before)
            return
        if self._doing and not self.tune.running:
            self._doing = False
            # When it really slept, nothing is left to do. Otherwise only one look came late.
            why = "stalled" if self.tune.last == "slept" and self.todo else self.tune.last
            self._ended(lab.PROFILE, why, points=self.tune.points, steps=self.tune.result and self.tune.result["steps"])
        if self.tune.running or not self.todo:
            self._break_since = None
            return
        if self.game["appid"]:
            return await self._end_measuring("game")
        self._break_since = self._break_since or now
        warm = s["control_temp"] is None or s["control_temp"] >= lab.BREAK_C
        if warm and now - self._break_since < lab.BREAK_S:
            return
        self._break_since = None
        await self._begin_test(self.todo.popleft(), now, before)

    async def _begin_test(self, test, now, before):
        self._tries[test] = self._tries.get(test, 0) + 1
        if test == lab.PROFILE:
            started = await self._start_tune(anyway=True)
            self._doing = started == "started"
            if not self._doing:
                self._ended(test, started)
                await decky.emit("lab", started)
            return
        self._needed_custom = self.settings["fan_needs_custom"]
        self._lab_test = test
        self.lab.begin(test, now, self.sensors["ac_online"])
        self._event("lab", test=test)
        await self._hand_over(before)
        await self._new_stage()

    async def _new_stage(self):
        """What the page has to do for it. It may not be there, then the recording says so."""
        if self.lab.shows("burst"):
            self.burst.begin(self.lab.test, self.lab.part)
        self._graphics_look(self.lab.test, self.lab.part)
        if self.lab.shows("closed"):
            await decky.emit("lab_page", False)
        elif (self.lab.shows("draw") or self.lab.shows("moving")) and time.monotonic() - self._page_at > 3:
            await decky.emit("lab_page", True)

    def _graphics_look(self, test, part):
        """Which program lets the graphics work when nobody plays."""
        if test in ("rest", "closed"):
            self.tasks.append(asyncio.get_running_loop().create_task(self._look_at_graphics(test, part)))

    async def _look_at_graphics(self, test, part):
        try:
            began = time.monotonic()
            found = await asyncio.to_thread(lab.graphics_time, self.sys)
            self.drawn.append({"test": test, "part": part, "at": round(began, 1), "took": round(time.monotonic() - began, 2), "ns": found})
        except Exception:
            decky.logger.exception("the graphics could not be looked at")

    def _ended(self, test, why, **more):
        self.done.append({"test": test, "ended": why, **more})
        self._event("lab", test=test, ended=why)
        if why in lab.STOPS:
            self.todo.clear()
        elif why in lab.AGAIN and self._tries.get(test, 0) < lab.TRIES:
            # Later, when it had time to cool down. The charger only gets in the way once.
            self.todo.insert(0 if why == "charger" else len(self.todo), test)

    async def _lab_news(self, news, before):
        if self.lab.running:
            if self.fan.gave_up:
                self.fan.reset(time.monotonic())
            after = self.now
            if before.parts() != after.parts() or before["power"] != after["power"]:
                await self._hand_over(before)
            await self._new_stage()
            return
        test = self._lab_test
        self._ended(test, news)
        self._graphics_look(test, "over")
        self._measured(before)
        await decky.emit("lab", news)
        if test == "closed":
            await decky.emit("lab_page", True)

    @setting
    async def run_tests(self, which, given, agreed=False):
        """"started", or why not. `which`: one of lab.BUTTONS, or "left" for those that did not get their turn.
        `given`: the answers about the room, the fan and so on. `agreed`: they were told that the results are sent
        at the end, and by whom they can be read."""
        before = (self.recorder.last or {}).get("left") or []
        stages, can = self._lab_tests()
        tests = [t for t in (before if which == "left" else lab.BUTTONS.get(which, ())) if t in can]
        answers = lab.answers(given)
        if not tests or answers is None or self.sensors.get("control_temp") is None:
            return "unavailable"
        if self._diagnosing() or self.bt.state or self.measuring or self._testing() or self.recorder.on or self._keeping:
            return "busy"
        ready = fantune.ready(self.sensors, self.game["appid"], 0)
        no = next((k for k in ("battery", "game") if not ready[k]), None)
        if no:
            return no
        if which in ("all", "diagnostic") and not self.sensors["ac_online"] and (self.sensors["battery_pct"] or 0) < lab.ALL_BATTERY:
            return "battery_all"
        try:
            more = await asyncio.to_thread(lab.details, self.sys, decky.DECKY_USER_HOME)
        except Exception:
            decky.logger.exception("the details could not be read")
            more = None
        self._facts = {**await self._report_data(), "more about it": more}
        self._off_at, self._break_since, self._doing = None, None, False
        self.answers, self.lab.tests, self.agreed = answers, stages, agreed is True
        self.plan = set(tests) if which in ("all", "diagnostic") else {*tests, *before}
        self.done, self.todo, self._tries, self.burst.found, self.drawn = [], deque(tests), {}, [], []
        self._saved_at, self._saved = time.monotonic(), 0
        await decky.emit("lab", "started")
        return "started"

    async def stop_tests(self):
        """Also with Kid Mode, like the other tests."""
        if self._testing():
            await self._end_measuring("cancelled")
        return True

    async def lab_state(self, drawing=False):
        """`drawing`: the page has the heavy picture on the screen."""
        now = self._page_at = time.monotonic()
        self._page = 2 if drawing else 1
        view = self.tune.view(now)
        left = self.lab.left(now) if self.lab.running else (1 - view["done"]) * lab.PROFILE_S if self.tune.running else 0
        last = self.recorder.last or {}
        stages, can = self._lab_tests()
        minutes = {b: math.ceil(lab.lasts(names, stages) / 60) + (3 if b in ("all", "diagnostic") else 0) for b, t in lab.BUTTONS.items() if (names := [n for n in t if n in can])}
        return {"testing": self._testing(), "finishing": self.recorder.on or self._keeping,
                "test": self.lab.test if self.lab.running else lab.PROFILE if self.tune.running else None,
                "part": self.lab.part if self.lab.running else view["part"], "moving": bool(self.lab.shows("moving")), "draw": self.lab.shows("draw") or 0,
                "left_s": round(left + lab.lasts(self.todo, self.lab.tests)), "minutes": minutes,
                "done": self.done or last.get("tests") or [], "answers": self.answers or last.get("answers"), "left": len(last.get("left") or []), "numbers": len(last.get("summary") or []),
                "cleaned": self.cleaned.view(),
                "charger": bool(self.sensors.get("ac_online")), "watts": self._watts_lately(), "temp": self.sensors.get("control_temp"), "rpm": self.rpm}

    async def lab_numbers(self):
        last = self.recorder.last or {}
        return {"at": last.get("at"), "rows": last.get("summary") or [], "version": last.get("version"),
                "profile": next((d.get("points") for d in reversed(last.get("tests") or []) if d["test"] == lab.PROFILE), None) or []}

    async def lab_report(self):
        """What Send report sends, to read. Long lists are cut."""
        run = (self.recorder.unsent() or self.recorder.runs or [None])[-1]
        return results.readable(run) if run else ""

    @setting
    async def hand_out(self, on):
        """The reports for a phone in the same Wi-Fi."""
        if not on:
            await self.handout.stop()
            return True
        if not update.is_test(own_version()) or not self.recorder.runs:
            return False
        try:
            return await self.handout.start()
        except OSError:
            return False

    async def results_state(self):
        run = self.recorder.last
        return {"run": run and {"at": run["at"], "sent": run["sent"], "agreed": bool(run.get("agreed")), "complete": bool(run.get("complete")), "ended": run["ended"]},
                "unsent": len(self._mine()), "recording": self.recorder.on, "busy": bool(self.sending and not self.sending.done()), "error": self.send_error,
                "phone": self.handout.url, "fetched": self.handout.fetched}

    def _mine(self):
        """What Send report sends. In the normal version nothing that a test version left behind."""
        return [r for r in self.recorder.unsent() if r.get("agreed") or update.is_test(own_version())]

    @setting
    async def send_results(self, note=""):
        """Somebody pressed Send report."""
        mine = self._mine()
        if not mine or self.sending and not self.sending.done():
            return False
        if isinstance(note, str) and note.strip():
            mine[-1]["note"] = note.strip()[:results.NOTE]
            self.recorder.save()
        self._send(mine)
        return True

    def _send(self, runs):
        self.send_error = None
        self.sending = asyncio.get_running_loop().create_task(self._send_results(runs))

    def _watch_sending(self, now):
        """A finished diagnostic goes out by itself, and again later when there was no internet."""
        if now < self._send_at or self._testing() or self.recorder.on or self._keeping or self.sending and not self.sending.done():
            return
        ready = self.recorder.ready()
        if ready:
            self._send_at = now + results.AGAIN_S
            self._send(ready)

    async def _send_results(self, runs):
        try:
            address = await asyncio.to_thread(results.mailbox, update.get_test if update.is_test(own_version()) else update.get)
            for run in runs:
                for wait in (5, 15, 40, None):      # the Wi-Fi may only just be back
                    try:
                        await asyncio.to_thread(results.post, address, run, self.info["model"])
                        break
                    except results.SendError as e:
                        if str(e) not in ("offline", "slow_down") or wait is None:
                            raise
                    await asyncio.sleep(wait)
                run["sent"] = True
                self.recorder.save()
            self._event("results", now="sent")
        except results.SendError as e:
            self.send_error = str(e)
            if str(e) not in ("offline", "slow_down"):
                self._send_at = time.monotonic() + results.LATER_S
            self._event("results", now="failed", why=str(e))
        except (OSError, KeyError, TypeError, ValueError) as e:
            self.send_error = "failed"
            decky.logger.exception("sending results failed")
            self._event("results", now="failed", why=type(e).__name__)

    async def _watch_tune(self, now, s):
        if not self.tune.running:
            return
        before, self._tune_work = self.now, self.tune.load.share
        news = self.tune.look(now, s, self.rpm, bool(self.game["appid"]), self.fan.gave_up is not None)
        if news:
            await self._tune_news(news, before)

    async def _tune_news(self, news, before):
        found = self.tune.result if news == "finished" else None
        # What it was doing in the last seconds shows in a report what else kept the processor or the graphics busy.
        seen = {"watts": round(fantune.mean([r[2] for r in self.tune.rows]), 1), "work": round(self._tune_work, 2),
                "gpu_busy": self.sensors.get("gpu_busy")} if self.tune.rows else {}
        self._event("fan_tune", now=news, **seen, **({k: found[k] for k in ("steps", "points", "hot")} if found else {}))
        if found:
            self.settings["tuned"] = found
            self._save()
        if not self.tune.running:
            self._measured(before)
        await decky.emit("fan_tune", news)

    @setting
    async def start_fan_tune(self):
        said = await self._start_tune()
        if said == "started":
            self.agreed = False         # that was for the diagnostic
        return said

    async def _start_tune(self, anyway=False):
        """"started", or why not. `anyway`: also when something else uses power, to find out what."""
        if not self._can_tune():
            return "unavailable"
        if self._diagnosing() or self.bt.state or self.measuring:
            return "busy"
        if not all(fantune.ready(self.sensors, self.game["appid"], 0 if anyway else self._watts_lately()).values()):
            return "not_ready"
        before, self._needed_custom = self.now, self.settings["fan_needs_custom"]
        self._off_at = None
        self.tune.begin(time.monotonic(), self.sensors["ac_online"])
        self._event("fan_tune", now="started")
        await decky.emit("fan_tune", "started")
        await self._hand_over(before)
        return "started"

    async def stop_fan_tune(self):
        """Also with Kid Mode, like the battery test."""
        if self.tune.running:
            await self._end_measuring("cancelled")
        return True

    @setting
    async def use_tuned(self, yes: bool, source=None):
        """With fan and power together, it counts for every choice there. Otherwise it is
        picked like any other fan speed."""
        if yes and not self._has_tuned() or self.measuring:
            return False
        before = self.now
        self.settings["tuned_on"] = bool(yes)
        self._save()
        self._event("tuned", on=bool(yes))
        shown = self._choices(self._data(self._which(source)))
        if shown.control() != "together" and (yes or shown.fan() == fantune.TUNED):
            return await self.set_fan_preset(fantune.TUNED if yes else "balanced", source)
        await self._hand_over(before)
        return True

    def _tune_view(self, shown):
        """None where it can't be done."""
        if not self._can_tune() and not self.tune.running:
            return None
        return {**self.tune.view(time.monotonic()), "ready": fantune.ready(self.sensors, self.game["appid"], self._watts_lately()),
                "idle_w": self._watts_lately(),
                "busy": bool(self._diagnosing() or self.bt.state or self.ct.running), "result": self.settings["tuned"],
                "used": shown.drives_fan() and shown.fan() == fantune.TUNED}

    def _promise(self):
        """What the USB-C port says. Without a charger only if it has changed since we look, because
        nobody knows whether every handheld takes it back when the plug is pulled."""
        return self._deal if self._deal != "?" and (self._deal_fresh or self.sensors.get("ac_online")) else None

    def _connected(self):
        return bool(self.sensors.get("ac_online") or self._promise())

    async def _watch_weak(self, now, s):
        """A window for a charger that gives too little: once for each time it is plugged in."""
        deal, before = charging.deal(self.sys), (self._deal, bool(self._ac_seen))
        self._deal_fresh = self._deal_fresh or self._deal != "?" and deal != self._deal
        self._deal, self._ac_seen = deal, bool(s["ac_online"])
        if not self._connected():
            self._charge.clear()
            self.losing, self._bad_since = False, None
            self._out_since = self._out_since or now
            if now - self._out_since >= OUT_S:
                self._in_since = self._told = None
                if self.eased and self.eased_for == "charger":
                    self._ease(None)
            return
        self._out_since = None
        if self._in_since is None or before != (deal, self._ac_seen):
            self._charge.clear()      # another charger, or it has just started to give something
            self._in_since, self._bad_since = now, None
        if s["battery_w"] is not None:
            self._charge.append(s["battery_w"])
        c = self._charging()
        if c["watts"] is not None:
            self.losing = c["watts"] < charging.LOSES or self.losing and c["watts"] < 0
        why, percent = c["why"], s["battery_pct"]
        bad = (why in ("small", "basic", "slow", "refused")
               or now - self._in_since >= NOTICE_SURE_S and (why == "loses" or why == "enough" and self.weak_charger
                   or why == "even" and percent is not None and percent < self.power.charge_stops_at() - FULL_ENOUGH))
        if not bad:
            self._bad_since = None
            return
        self._bad_since = self._bad_since or now
        if (not self.settings["charger_notice"] or self._diagnosing() or self.low.state in ("due", "open") or self.eased
                or self._told and (self._told != "slow" or why == "slow")
                or now - self._in_since < NOTICE_S or now - self._bad_since < NOTICE_HOLDS_S):
            return
        self._told = why
        self._event("charger_notice", why=why, watts=c["watts"], promised=(c["deal"] or {}).get("watts"), battery=percent)
        await decky.emit("charger_notice", {**c, "percent": percent, "offer": self._offer(c["watts"])})

    def _offer(self, flow):
        """Fewer watts, where that is possible here."""
        if not self.supported or self.saving or self.eased or not self.power.works():
            return None
        found = charging.lighter(self._limit(), flow, {n: self._watts_of(n) for n in ("aaa", "middle", "indie")})
        return found and dict(zip(("name", "watts", "charges"), found))

    async def _watch_stream(self, now, s):
        """A window when a stream starts, see streaming.py. Once for each stream."""
        if now - self._stream_at < streaming.LOOK_S:
            return
        self._stream_at = now
        news = self.stream.look(now, await asyncio.to_thread(streaming.running, self.sys))
        if news:
            self._event("stream", now=news)
            self._stream_told = False
        if news == "over" and self.eased and self.eased_for == "stream":
            self._ease(None)
        if (not self.stream.on or self._stream_told or not self.settings["stream_notice"]
                or self.low.state in ("due", "open")):
            return
        self._stream_told = True      # also when there is nothing to offer: no window in the middle of it
        offer = self._stream_offer()
        if offer:
            await decky.emit("stream_notice", offer)

    def _stream_offer(self):
        """The lowest choice, unless that or something lower is in use already."""
        if (not self.stream.on or not self.supported or self.saving or self.eased or self._diagnosing()
                or self.bt.state or self.measuring or not self.power.works()):
            return None
        now, watts = self.now, self._watts_of("indie")
        power = self._row(now) if now["power_owner"] == "app" else None
        if power == "indie" or power == "own" and watts and now.profile()[1]["tdp"] <= watts:
            return None
        return {"name": "indie", "watts": watts}

    async def ease_stream(self):
        """The button in that window. Works with Kid Mode too, like ease()."""
        offer = self._stream_offer()
        if not offer:
            return False
        self._ease(offer["name"], "stream")
        return True

    def _ease(self, name, why=None):
        before, self.eased = self.now, name
        self.eased_for = name and why
        self._event("eased", choice=name, why=why)
        # Not awaited: handing back the power is slow, and this can be the fan loop.
        self.tasks.append(asyncio.get_running_loop().create_task(self._hand_over(before)))

    async def ease(self):
        """The button in that window. Works with Kid Mode too: it only takes away watts, and only
        until the charger is out."""
        offer = self._offer(self._charging()["watts"]) if self._connected() else None
        if not offer:
            return False
        await self._stop_diagnosis()
        self._ease(offer["name"], "charger")
        return True

    @setting
    async def stop_easing(self):
        if self.eased:
            self._ease(None)
        return True

    def _charging(self):
        """How charging goes, for the panel and the report."""
        s, deal = self.sensors, self._promise()
        plugged, flow = bool(s.get("ac_online")), None
        if len(self._charge) >= 15:
            flow = round(sum(self._charge) / len(self._charge), 1)
        why = charging.why(plugged, flow, s.get("battery_pct"), s.get("battery_status"),
                           self.power.charge_stops_at(), deal, self.hand.charger)
        if plugged and s.get("battery_w") is None:
            why = None
        return {"plugged": plugged, "watts": flow, "deal": deal, "why": why, "needs": self.hand.charger}

    def _health(self):
        now = time.monotonic()
        if self._health_seen is None or now - self._health_seen[0] >= HEALTH_S:
            self._health_seen = now, charging.health(self.sys, hw.battery(self.sys))
        return self._health_seen[1]

    def _minutes_left(self):
        """Until the battery is empty, if everything stays as it is now."""
        flow, held = self._average_flow(), self.sensors.get("battery_wh")
        return round(held / -flow * 60) if flow is not None and flow < -0.5 and held else None

    def _something_happened(self, now):
        """The charger or a wake-up. Many devices then change their watts by themselves,
        and do not say so."""
        self._looked_at = -1e9            # the limits may be others now
        if self.hand.presets and not self.hand.cycles:
            self._force = True
            self._calm_at = now + CALM_S
        self._repeat = [max(self._calm_at, now) + s for s in REPEAT_S]

    def _switch(self, source, saving, percent=None, before=None):
        before, first = before or self.now, self.source is None
        started = saving and not self.saving
        self._event("choices", now="save my game" if saving else source, battery=percent)
        self.source, self.saving = source, saving
        self._force = True
        # Not awaited: handing back the power is slow, and this can be the fan loop.
        jobs = [] if first else [self._hand_over(before)]
        if started:
            jobs.append(decky.emit("saving_started", percent))
        loop = asyncio.get_running_loop()
        self.tasks[2:] = [t for t in self.tasks[2:] if not t.done()] + [loop.create_task(j) for j in jobs]

    def _stop_saving(self):
        self.saving_stopped = True
        self._switch(self.source, False)

    def _extras(self):
        """What is switched off or dimmed while the battery is almost empty."""
        return [e for e in EXTRAS if self.saving and self.settings[f"save_{e}"]]

    def _watch_noise(self, now, temp, s):
        """Writes down every switch between roaring and quiet, with what was going on."""
        if self.rpm is None or temp is None or self._diagnosing():
            return
        loud = True if self.rpm >= LOUD_RPM and temp < 55 else False if self.rpm <= QUIET_RPM else None
        if loud is None or loud == self.loud:
            self._loud_since = None
            return
        self._loud_since = self._loud_since or now
        if now - self._loud_since < 10:
            return
        self.loud, self._loud_since = loud, None
        if not self.ec_ok:
            self._event("fan_loud" if loud else "fan_quiet", rpm=self.rpm, temp=temp, mode=self._mode,
                        plugged_in=s["ac_online"], battery=s["battery_pct"])
            return
        self._event("fan_loud" if loud else "fan_quiet", rpm=self.rpm, temp=temp, mode=self._mode,
                    override=self.full_speed, table_on=self.ec.switch(), plugged_in=s["ac_online"],
                    battery=s["battery_pct"], uptime=round(boottime()),
                    since_wake=None if self.woke_at is None else round(now - self.woke_at),
                    awake=self.ec.system_state(), chip=self.ec.chip_temps())
        self.states.keep("loud" if loud else "quiet", self.ec.snapshot(), rpm=self.rpm, temp=temp, mode=self._mode,
                         driving=self.fan.driving)

    def _watch_wake(self, now, temp):
        """Once, the roaring fan stopped after a wake-up and came back later. This
        records second by second what the chip was told and what it did."""
        if not self.ec_ok or self.woke_at is None or not self.wakes or now - self.woke_at > WAKE_LOG_S:
            return
        self.wakes[-1][1].append((round(now - self.woke_at), self.rpm, temp, self.ec.switch(), self.full_speed,
                                  self.ec.system_state(), self._mode, *self.ec.chip_temps().values()))

    async def _watch_stopped(self, now, temp):
        """A fan that stands still although it is hot, or that says itself that it is stuck."""
        why = None
        if self.rpm == 0:
            why = "broken" if hw.fan_fault(self.sys) else "hot" if temp is not None and temp >= STOPPED_HOT_C else None
        if why is None:
            if self.fan_stopped:
                self._event("fan_runs_again", rpm=self.rpm)
                await decky.emit("fan_runs_again")
            self.fan_stopped = self._stopped_since = None
            return
        if self._stopped_since is None:
            self._stopped_since = now
        elif now - self._stopped_since >= 10:
            self.fan_stopped = why
            self._event("fan_stopped_hot", temp=temp, why=why, driving=self.fan.driving)
            self._stopped_since = now + 120   # warn again in two minutes if it lasts
            await decky.emit("fan_stopped_hot", temp, why)

    async def _watch_slow(self, now, s):
        """After sleep some handhelds stay at a few watts or at the lowest clock, whatever
        is asked. A light game looks different: it does not keep the graphics chip busy."""
        cure, watts, mhz = self.hand.slow_cure, s["apu_w"], s["gpu_mhz"]
        if not cure or self.woke_at is None or (s["gpu_busy"] or 0) < BUSY or (s["control_temp"] or 100) >= STOPPED_HOT_C:
            self._slow_since = None
            return
        if cure == "plug":
            allowed = self._limit() or self.power.mode_watts(self._mode, self._ac)
            stuck = watts is not None and watts < SLOW_W <= allowed / 1.5
        else:
            # With few watts the lowest clock is right, also in a big game.
            stuck = (mhz is not None and 0 < mhz <= SLOW_MHZ and self.power.gpu_level() == "auto"
                     and (self._limit() or 0) >= ENOUGH_W and not self._downloads)
        if not stuck:
            self.stays_slow = self._slow_since = None
            return
        self._slow_since = self._slow_since or now
        if now - self._slow_since >= SLOW_S and not self.stays_slow:
            self.stays_slow = cure
            self._event("slow_after_sleep", watts=watts, mhz=mhz)
            await decky.emit("slow_after_sleep", cure)

    def _compare_fans(self, now, temp):
        """With chosen speeds the fans of an Xbox Ally X were measured never to go below
        about half, while ASUS's automatic stops them. Who wants it quiet should know."""
        louder = False
        if self.fan.whole_curve and self.rpm is not None and temp is not None and temp < 60:
            before = self._auto_rpm.get(temp // 5)
            if not self.fan.driving:
                self._auto_rpm[temp // 5] = self.rpm if before is None else min(before, self.rpm)
            else:
                louder = before is not None and self.rpm > before + LOUDER_RPM
        self._louder_since = (self._louder_since or now) if louder else None
        self.auto_quieter = louder and now - self._louder_since >= 60

    def _watch_limit(self, now, watts):
        """On a handheld nobody tried, a file that takes the watts proves nothing yet."""
        limit = self._limit()
        limit = limit and max(limit, self.power.rails().get("ppt_pl2_sppt") or 0)     # some allow that for long
        if self.device["tested"] or not limit or watts is None or not self._enabled("tdp"):
            self._over_since, self.limit_ignored = None, False
        elif watts <= limit * 1.25 + 2:
            self._over_since = None
            if watts > limit * 0.6:
                self.limit_ignored = False
        else:
            self._over_since = self._over_since or now
            if now - self._over_since >= OVER_S and not self.limit_ignored:
                self.limit_ignored = True
                self._event("limit_ignored", watts=watts, limit=limit)

    async def _alert(self, now, temp):
        if not self.settings["alert_enabled"] or temp is None or temp < self.settings["alert_temp"]:
            self._hot_since = None
            return
        self._hot_since = self._hot_since or now
        if now - self._hot_since >= 10 and now - self._last_alert >= 120:
            self._last_alert = now
            await decky.emit("temp_alert", temp)

    def _new_stats(self):
        return {"seconds": 0, "temp_max": None, "temp_sum": 0, "samples": 0, "above_85_s": 0,
                "rpm_max": None, "watts_max": None}

    def _update_stats(self, temp, watts):
        st = self.stats
        st["seconds"] += 1
        if temp is not None:
            st["temp_sum"] += temp
            st["samples"] += 1
            st["above_85_s"] += temp >= 85
        for k, v in (("temp_max", temp), ("rpm_max", self.rpm), ("watts_max", watts)):
            if v is not None:
                st[k] = v if st[k] is None else max(st[k], v)

    # ------------------------------------------------------------ power loop
    async def _power_loop(self):
        last_check = last_charge = -1e9
        while True:
            try:
                await asyncio.sleep(1)
                now = time.monotonic()
                asleep = boottime() - now
                if self.supported:
                    await self._look(now)
                if asleep - self._asleep > 3:
                    await self._woke_up(now)
                self._asleep = asleep
                if now >= self._count_at:
                    self._count_at = now + COUNT_AGAIN_S
                    self.counting = asyncio.get_running_loop().create_task(self._count())      # not awaited: the internet can be slow
                if not self.supported or self._diagnosing():
                    continue
                if self.source is None:
                    continue      # the first look at the charger comes first
                for extra, ok in (await asyncio.to_thread(self.saver.sync, self._extras())).items():
                    self._event("battery_saver", extra=extra, on=extra in self.saver.changed, ok=ok)
                if now - last_charge >= 60:
                    last_charge = now
                    await asyncio.to_thread(self._hold_charge)
                if now < self._calm_at or self.button.on:
                    continue
                await self._put_back()
                if not any(self._enabled(p) for p in PARTS):
                    self._applied = self.applied_tdp = None
                    continue
                key, prof = self.now.profile()
                prof = dict(prof)
                if self._enabled("tdp"):
                    self._note_mode(now)     # so a press of the Legion button is not undone
                    key, prof = self.now.profile()
                    prof = dict(prof)
                    self._power_target(prof)
                if self._enabled("tdp") and "mode" not in prof and self.settings["heat_cap_enabled"] and not self.measuring:
                    cap = self.heat.tick(now, self.sensors.get("control_temp"), self.settings["heat_cap_temp"],
                                         self.settings["heat_cap_minutes"] * 60, prof["tdp"])
                    prof["tdp"] = prof["tdp"] if cap is None else min(prof["tdp"], cap)
                else:
                    self.heat.clear()
                if self._enabled("tdp") and not self.power.ready("mode" not in prof):
                    self.power_status = "failed"
                    if not (self._enabled("gpu") or self._enabled("cpu")):
                        continue
                held = self._battery_holds(now)
                if now < self._stir_until and self._enabled("tdp") and not held and self.heat.cap is None:
                    prof = self.power.other(prof)
                if (self._force or self._repeat or self._applied != (key, prof)) and await self._downloading():
                    self._force = True      # as soon as it is over
                    continue
                again = bool(self._repeat) and now >= self._repeat[0] and not held
                while self._repeat and now >= self._repeat[0]:
                    self._repeat.pop(0)
                if again and "mode" not in prof and self._enabled("tdp"):
                    await self._apply(prof, again=True)
                elif self._force or self._applied != (key, prof):
                    self._force = False
                    self._applied = (key, dict(prof))
                    last_check = now
                    self.corrections.clear()
                    self.insist = True
                    await self._apply(prof)
                elif not held and now - last_check >= self._pause() and (self.insist or self.kid.locked()):
                    last_check = now
                    if await asyncio.to_thread(self.power.matches, prof, self._enabled):
                        if self.power_status == "yielded":
                            self.power_status = "ok"      # SteamOS put it back
                    elif not self.hand.insist and now >= self.quiet_until and self.power_status in ("ok", "yielded"):
                        if self.power_status == "ok":
                            self._event("power_changed_elsewhere", watts=self.power.steady())
                        self.power_status = "yielded"
                    else:
                        while self.corrections and now - self.corrections[0] > 60:
                            self.corrections.popleft()
                        if self.hand.cycles or now >= self.quiet_until:
                            self.corrections.append(now)      # before that, a refused try is normal elsewhere
                        self._event("power_changed_elsewhere", mode=self.power.mode())
                        if len(self.corrections) >= TUG_LIMIT:
                            self.insist = False   # stop, do not fight
                            if self.power_status == "ok":
                                self.power_status = "contested"
                            self._event("power_stopped", status=self.power_status)
                        else:
                            await self._apply(prof)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                decky.logger.exception("power loop error")
                self._event("error", where="power", error=f"{type(e).__name__}: {e}")

    def _pause(self):
        """Seconds between two looks at whether everything is still as asked."""
        if not self.insist:
            return LOCKED_CHECK_S
        return CHECK_SELDOM_S if self.hand.takes_once else CHECK_EVERY_S

    async def _look(self, now):
        """Reads the watts, which can take seconds, away from this loop's own thread."""
        if now - self._looked_at < (LOOK_OPEN_S if now - self._asked_at < 5 else LOOK_S):
            return
        self._looked_at, plugged = now, self._ac
        mode = await asyncio.to_thread(self.power.look)
        if mode and mode == self._mode and now - self._mode_since >= 5 and self.power.steady() and not self._held:
            self.seen_watts[mode, plugged] = self.power.steady()

    def _battery_holds(self, now):
        """At a low battery some Lenovos keep their own watts and drop ours. Never fight that."""
        percent, limit = self.sensors.get("battery_pct"), self.hand.low_battery
        held = percent is not None and percent <= limit
        if held != self._held:
            self._held, self._force = held, True
            if not held:
                self._something_happened(now)     # the files may show our watts already, although it dropped them
            self._event("low_battery_limit", on=held)
        return held

    async def _apply(self, prof, again=False):
        held = self._battery_holds(time.monotonic())
        ok = await asyncio.to_thread(self.power.apply, prof, self._enabled, again, 1 if held else 3)
        self.power_status = "ok" if ok else "low_battery" if held else "failed"
        self._looked_at = -1e9
        self._flow.clear()          # what the battery gave before says nothing about now
        mode = prof.get("mode")
        self.applied_tdp = prof["tdp"] if self._enabled("tdp") and not mode else None
        self._event("power_applied", ok=ok, tdp=self.applied_tdp, mode=mode)

    async def _woke_up(self, now):
        if self.woke_at is not None and now - self.woke_at < 5:
            return   # Steam and our own clock both noticed the same wake-up
        self.woke_at, self._off_at = now, None
        await self._end_measuring("slept")
        self.low.woke()
        if self.fan_test and self.fan_test.running:
            self.fan_test.stop = "sleep"      # it puts the fan back first
        else:
            await self._stop_diagnosis()      # its measurements are worth nothing now
        self.quiet_until = now + SETTLED_S
        self.os_mode = None
        self._event("woke_up", rpm=self.rpm, was_loud=self.loud)
        self.wakes.append((time.strftime("%m-%d %H:%M:%S"), []))
        if self.ec_ok and self.before_sleep:
            self.wakes[-1][1].append("changed in the chip: " + (
                "; ".join(hw.snapshot_diff(self.before_sleep, self.ec.snapshot())) or "nothing"))
        if self.fan_ok:
            self.fan.reset(now)
            if self.fan.whole_curve:
                self.fan.woke(now)
        self._force = True
        self._something_happened(now)
        self.stays_slow = self._slow_since = None
        if self.hand.stir and self.power.works():
            # An owner of a ROG Ally compared: with a plugin that wrote the same watts again it
            # stayed at a few watts after a long sleep. With one that first wrote others it did
            # not (SimpleDeckyTDP, BSD-3). One comparison, so this is likely, not proven.
            self._stir_until = now + STIR_S
            self._repeat.append(now + STIR_S + REPEAT_S[1])

    # ------------------------------------------------------------ called by the panel
    def _watts_of(self, choice):
        """What the panel writes next to a choice. A device that can tell knows best."""
        if not self.power.works():
            return None
        preset, plugged = self.hand.presets.get(choice), bool(self._ac)
        seen = [self.seen_watts.get((m, plugged)) for m in preset.modes] if preset and not preset.write else []
        if not self.device["tested"] and any(seen):
            return next(w for w in seen if w)
        return self.power.watts(choice, plugged)

    def _row(self, choices):
        """The choice to mark: the closest one, where this handheld lacks what was picked."""
        choice = choices.game_mode()
        if choice == "own" and self._lacks(choice):
            choice = nearest(choices.profile()[1]["tdp"])
        return "aaa" if choice == "full" and self._lacks(choice) else choice

    def _lacks(self, choice):
        """Not every handheld takes watts, and few have something above AAA."""
        return choice == "own" and not self.power.takes_watts() or choice == "full" and not self._has_full()

    def _limit(self):
        """The steady watts in force, or None where nobody can know them."""
        steady = self.power.steady()
        if steady is None and self.applied_tdp and self.power_status == "ok":
            steady = self.power.rail_targets(self.applied_tdp).get("ppt_pl1_spl")
        return steady

    def _has_full(self):
        """Something above AAA. On a Steam Deck only if its owner has raised the limit."""
        return self.power.takes_watts() and (
            self.hand.full or bool(self.hand.caps) and self.power.top() > self.hand.caps[1])

    def _abilities(self):
        """What this handheld has. The panel shows nothing else."""
        hand, cpu = self.hand, self.power.cpu_options()
        return {
            "power": self.power.works(), "own": self.power.takes_watts(), "full": self._has_full(), "lights": hand.lights,
            # This handheld can do it, but this version of Linux lacks the files.
            "power_missing": bool(hand.presets) and not self.power.works(),
            "watts_missing": hand.takes_watts and not self.power.takes_watts(),
            "modes": hand.profile is not None,
            # The watts files only repeat what was asked for, so they are not shown as facts.
            "asked_only": hand.asked_only,
            # Whether the watts next to the choices are certain: set by us, or tried on a real one.
            "exact": self.device["tested"] or bool(hand.presets) and all(p.write for p in hand.presets.values()),
            "short": self.power.rail_targets(1).get("ppt_pl2_sppt"),     # short bursts never go below this
            # "curve": the handheld can also run it by itself, so that is one of the choices.
            "fan": None if not self.fan_ok else "chip" if hand.fan == "chip" else "curve",
            "fan_missing": bool(hand.fan) and not self.fan_ok,
            "fan_slowest": SLOWEST if hand.fan == "curve" else 0,
            "fan_program": self.device["family"] == "deck",
            "charge_full": hand.charge_zero and (self.power.charge_type() == "0" or self.settings["charge_full"]),
            "heat_floor": self.heat.floor, "gpu": self.power.gpu_level() is not None,
            "cpu": bool(cpu["governors"] or cpu["boost_supported"]),
        }

    async def get_state(self, source=None):
        if self.waits:
            return None
        self._asked_at = time.monotonic()
        if self.picked.get() != self.pick:      # the other app has the same list
            self._start_over()
        source = self._which(source)
        shown = self._choices(self._data(source))
        key, prof = shown.profile()
        sets, there = self.settings["sets"], others()
        st = dict(self.stats)
        st["temp_avg"] = round(st.pop("temp_sum") / st["samples"], 1) if st["samples"] else None
        return {
            "version": own_version(),
            "supported": self.supported, "info": self.info, **self._welcome(),
            "handheld": {**self.device, "maker": self.hand.maker, "works": self.settings["works"],
                         "unfit": self.hand.unfit},
            "can": self._abilities(),
            "watts": {c: self._watts_of(c) for c in ("indie", "middle", "aaa", "full")} if self.hand.presets else {},
            "limit": self._limit(), "limit_ignored": self.limit_ignored, "fan_stopped": self.fan_stopped,
            "stays_slow": self.stays_slow,
            "ec_ok": self.ec_ok, "ec_error": self.ec.error if self.ec else None, "old_bios": self.old_bios,
            "settings": {**{k: v for k, v in self.settings.items() if k != "sets"},
                         **{k: v for k, v in shown.data.items() if k != "profiles"},
                         "ac_profiles": False},   # only for the page of 1.9
            "source": {"in_use": self._which(None), "shown": source, "live": self._in_use(source),
                       "by": self.settings["switch_by"],
                       "follows": source in SOURCES and sets[source] is None and any(sets[k] for k in SOURCES),
                       "split": source in SOURCES and all(sets[k] for k in SOURCES)},
            "kid": self.kid.view(),
            # The sister app: None when it is not installed, else whether it is on.
            "diagnostic": self._diagnostic(), "developer": self.settings["developer"], "is_test": update.is_test(own_version()),
            "others": there, "out": self.out, "sister": there["glowy"],      # older pages only know the second one
            "saving": {"on": self.saving, "stopped": self.saving_stopped,
                       "waiting": self.saver.waiting(self._extras())},
            "battery": {"minutes_left": self._minutes_left(), "weak_charger": self.weak_charger},
            "charging": self._charging(), "health": self._health(), "eased": self.eased,
            "eased_for": self.eased_for if self.eased else None, "stream": {"on": self.stream.on, "offer": self._stream_offer()},
            "battery_test": self._battery_view(), "cooling_test": self._cooling_view(), "fan_tune": self._tune_view(shown),
            "sensors": self.sensors, "rpm": self.rpm, "mode": self._mode,
            "mode_change": None if self.mode_change is None else {
                "was": self.mode_change["was"], "by_plugin": self.mode_change["by_plugin"],
                "ago": round(time.monotonic() - self.mode_change["at"])},
            "chip_states": {k: v["when"] for k, v in self.states.data.items()},
            "fan": {**self.fan.view(), "choice": shown.fan(), "guard_temp": GUARD_C, "auto_quieter": self.auto_quieter,
                    "step_temps": STEP_TEMPS, "presets": {k: self._speeds(k) for k in (*PRESETS, *([fantune.TUNED] if self._has_tuned() else []))},
                    "modes": {}},   # only for the page of version 1.6.0, see gpu_modes
            "power": {
                "status": self.power_status, "ready": self.power.ready(),
                "key": key, "profile": prof, "has_game_profile": self._game_key() in shown["profiles"],
                "rails": self.power.rails(), "tdp_range": self.power.tdp_range(),
                "full": self.power.rail_targets(self.power.top()),
                "gpu_range": self.power.gpu_range(),
                "gpu_modes": GPU_MODES,   # right after an update the page of 1.6.0 may still be open, and needs it
                "cpu": self.power.cpu_options(), "cap": self.heat.cap,
                "charge_supported": self.hand.charge_limit and self.power.charge_type() is not None,
                "charge_type": self.power.charge_type(), "charge_limited": self.power.charge_limited(),
            },
            "game": self.game, "stats": st, "conflicts": self.conflicts,
            "chip_temps": self.ec.chip_temps() if self.ec_ok else None,
            "full_speed": self.full_speed,
            "override_contested": bool(self.full_speed) and len(self.override_cleared) >= OVERRIDE_TRIES,
            "report_path": self.report_path,
            "fan_test": self._test_view(),
            "diag": {"running": self._diagnosing() and self.diag is not None, "stage": self.diag.stage if self.diag else None,
                     "done": self.diag.done if self.diag else 0, "result": self.diag.result if self.diag else None},
            "steamos_mode": self.steamos_mode,
            "game_mode": self._row(shown),
            "control": shown.control(),
            "legion_button": {"linux": "right", "windows": "left"}.get(self.os_mode) if self.device["tested"] else None,
            "import_sources": [],   # only for the page of 1.9
        }

    async def get_history(self):
        now = time.monotonic()
        return [[round(now - t), temp, rpm, req] for t, temp, rpm, req, _ in list(self.history)[::2]]

    @setting
    async def set_setting(self, name: str, value, source=None):
        """Every on/off switch and plain number in the panel."""
        s = self.settings
        if name in cfg.SET_NAMES:
            return await self._edit(source, {name: value}, lambda c: c.set(name, value))
        if name in cfg.BOOLS:
            value = bool(value)
        elif name in cfg.RANGES:
            lo, hi = cfg.RANGES[name]
            value = max(lo, min(hi, int(value)))
        else:
            return False
        if not self.supported and name in ("keep_override_off", *CHARGE):
            return False
        before = self.now
        s[name] = value
        if value and name in ("charge_limit", "charge_full"):      # one or the other
            s["charge_full" if name == "charge_limit" else "charge_limit"] = False
        s["charge_once"] = s["charge_once"] and s["charge_limit"]
        self._save()
        self._event("setting", name=name, value=value)
        if name == "save_game":
            self.saving_stopped = False
        if name in ("switch_level", "save_game", "save_game_level"):
            self._look_again(before)
        self._force = True
        if name in CHARGE:
            await asyncio.to_thread(self._hold_charge)
        return True

    def _hold_charge(self):
        """Every minute as well, because a restart or SteamOS can change it."""
        s = self.settings
        if self.bt.fills:
            self.power.charge_once()
            return
        if self.supported and s["charge_limit"]:
            self.power.charge_once() if s["charge_once"] else self.power.limit_charge()
            return
        self.power.restore("charge")
        if self.supported and s["charge_full"]:
            self.power.charge_fully()

    @setting
    async def follow_other(self, source=None):
        """Forget the choices for this source, and use those of the other one again."""
        sets, source = self.settings["sets"], self._which(source)
        if source not in SOURCES or not all(sets[k] for k in SOURCES):
            return False
        await self._stop_diagnosis()
        before = self.now
        sets[source] = None
        self._save()
        self._event("follows_other", source=source)
        if self.now.data is not before.data:
            await self._hand_over(before)
        return True

    @setting
    async def set_switch(self, by: str):
        """What decides which choices are used: always the same, the charger, or the
        battery level."""
        if by not in SWITCHES or not self.supported:
            return False
        await self._stop_diagnosis()
        if by == self.settings["switch_by"]:
            return True
        before, sets = self.now, self.settings["sets"]
        used = self._data(self._which(None))
        if used is not EMPTY and by == "same":              # start from what is used now
            sets["always"] = copy.deepcopy(used)
        elif used is not EMPTY and not any(sets[k] for k in SOURCES):
            sets["battery"] = copy.deepcopy(used)
        self.settings["switch_by"] = by
        self._save()
        self._event("setting", name="switch_by", value=by)
        self._look_again(before)
        return True

    def _look_again(self, before):
        """After a setting changed that decides which choices are used."""
        if self.source is None or self._diagnosing():
            return
        percent = self.sensors.get("battery_pct")
        source, saving = situation((None, False), self.settings, bool(self._ac), percent)
        saving = saving and not self.saving_stopped
        if (source, saving) != (self.source, self.saving):
            self._switch(source, saving, percent, before)

    @setting
    async def stop_saving(self):
        """Back to the own choices, although the battery is almost empty."""
        if self.saving:
            self._event("saving_stopped")
            self._stop_saving()
        return True

    @setting
    async def set_control(self, how: str, source=None):
        """Fan and power "together", "separate", or "off": everything back as it was."""
        return await self._edit(source, {"control": how}, lambda c: c.set_control(how))

    @setting
    async def set_game_mode(self, name: str, source=None):
        if self._lacks(name):
            return False
        return await self._edit(source, {"choice": name}, lambda c: c.set_game_mode(name))

    @setting
    async def set_power(self, name: str, source=None):
        if self._lacks(name):
            return False
        return await self._edit(source, {"power": name}, lambda c: c.set_power(name))

    @setting
    async def set_fan_preset(self, name: str, source=None):
        return await self._edit(source, {"fan": name}, lambda c: c.set_fan(name))

    @setting
    async def set_engine(self, part: str, value: str, source=None):
        return await self._edit(source, {part: value}, lambda c: c.set_engine(part, value))

    @setting
    async def set_steps(self, steps: list, source=None):
        return await self._edit(source, {"steps": steps}, lambda c: c.set_steps(steps))

    async def retry_fan(self):
        self.fan.reset(time.monotonic())
        self._event("retry")
        return True

    async def restart_fan_program(self):
        """Steam Deck: starts Valve's own fan program again. Its settings stay as they are."""
        if self.device["family"] != "deck":
            return False
        ok = await asyncio.to_thread(system.systemctl, "restart", "jupiter-fan-control")
        self._event("fan_program_restarted", ok=ok)
        return ok

    async def get_makers(self):
        """The handhelds to pick from, for a device that hides its name or says a wrong one."""
        return devices.makers()

    @setting
    async def pick_handheld(self, picked=None):
        """An id from there. None: find out by itself again. Everything is switched off with it."""
        if not self.picked.put(picked):
            return False
        self._event("handheld_picked", id=picked)
        if self.picked.get() != self.pick:
            self.settings["handheld"] = ""      # so that nothing carries on, also not on the same model
            self._save()
            await self._start_over()
        return True

    def _own_name(self):
        """What the handheld calls itself, whatever was picked by hand."""
        return self.info["model"] or "?"

    def _welcome(self):
        """`asked`: one of the other apps has been told already which handheld this is."""
        new = self.settings["welcomed"] != self._own_name()
        asked = new and any(system.noted(decky.DECKY_HOME, a.names, "welcomed") == self._own_name() for a in update.OTHERS)
        return {"welcome": new, "asked": asked}

    async def welcomed(self):
        """The welcome window was read, and comes back only on another handheld."""
        self.settings["welcomed"] = self._own_name()
        if self.device["id"] == MEASURED:       # nothing to ask, and for somebody new it is no news either
            self.settings["invited"] = self._own_name()
        self._save()
        return True

    def _diagnostic(self):
        """`invite`: the window about it was not shown yet. Only on handhelds this app knows by name."""
        now, last = time.monotonic(), self.recorder.last or {}
        left = self.lab.left(now) if self.lab.running else (1 - self.tune.view(now)["done"]) * lab.PROFILE_S if self.tune.running else 0
        return {"invite": self.supported and self.settings["invited"] != self._own_name(), "measured": self.device["id"] == MEASURED,
                "running": self._testing(), "left_s": round(left + lab.lasts(self.todo, self.lab.tests)) if self._testing() else 0,
                "sent": bool(last.get("sent") and last.get("agreed"))}

    async def invited(self):
        """The window was seen. It never comes twice on the same handheld."""
        self.settings["invited"] = self._own_name()
        self._save()
        return True

    async def tell_works(self, works):
        """The owner's own answer on a handheld nobody tried before. It goes into the report."""
        self.settings["works"] = works if isinstance(works, bool) else None
        self._save()
        self._event("works", answer=self.settings["works"], fan=self.fan.status, rpm=self.rpm)
        return True

    # ------------------------------------------------------------ full diagnosis
    def _diagnosing(self):
        return self.diag_task is not None and not self.diag_task.done()

    async def start_diagnosis(self):
        temp = self.sensors.get("control_temp")
        if self.kid.locked():
            return "locked"
        if not self.ec_ok:
            return "unavailable"
        if self._diagnosing() or self.bt.running or self.measuring:
            return "running"
        if self.game["appid"]:
            return "game"
        if temp is None or temp >= START_C:
            return "too_warm"
        self.fan_test = None
        self.diag = Diagnosis(self.ec, self.fan, self.power,
                              lambda: (time.monotonic(), self.sensors.get("control_temp"), self.rpm),
                              asyncio.sleep, override_mark(), self._event)
        self.diag_task = asyncio.get_running_loop().create_task(self._diagnose())
        return "started"

    async def _diagnose(self):
        self.fan.status = "checking"
        try:
            found = static_findings(self.info, self.sensors, self.ec.chip_temps())
            r = await self.diag.run()
            r["findings"] += found + [{"code": "other_tool", "name": c["name"]} for c in self.conflicts]
            self.fan.reset(time.monotonic())
            if r["conclusion"] not in ("works_now", "table_fixes_it", "override_was_stuck", "stopped"):
                self.fan.gave_up = "mismatch"   # do not start another round on a fan known not to listen
            await self.save_report()
            await decky.emit("diagnosis_done", r["conclusion"])
        except asyncio.CancelledError:
            self.fan.reset(time.monotonic())
            raise
        except Exception as e:
            decky.logger.exception("diagnosis error")
            self._event("error", where="diagnosis", error=f"{type(e).__name__}: {e}")
            self.fan.reset(time.monotonic())
        finally:
            self._force = True

    async def _stop_diagnosis(self):
        if self._diagnosing():
            self.diag_task.cancel()
            await asyncio.gather(self.diag_task, return_exceptions=True)
            self._event("diagnosis_cancelled")

    async def stop_diagnosis(self):
        await self._stop_diagnosis()
        return True

    # ------------------------------------------------------------ fan test
    def _see(self, s=None):
        """What the fan test watches, once a second."""
        s = s or hw.read_sensors(self.sys)
        now = time.monotonic()
        return {"now": now, "asleep": boottime() - now, "cpu": s.get("cpu_c"), "gpu": s.get("gpu_c"), "fault": hw.fan_fault(self.sys),
                "rpm": self.rpm if s is self.sensors else hw.fan_rpm(self.sys), "mode": self.power.mode(),
                "plugged": s.get("ac_online"), "game": self.game["appid"]}

    def _test_blocked(self):
        """Why it cannot start right now, or None."""
        s, now = self.sensors, time.monotonic()
        temps = [temp for at, temp, *_ in self.history if now - at <= fantest.RISING_S]
        awake = boottime() if self.woke_at is None else now - self.woke_at
        return fantest.before_test(self._see(s), temps, s.get("battery_pct"), s.get("ac_online"), awake, self._downloads,
                                   any("fan" in c["controls"] for c in self.conflicts))

    def _test_view(self):
        """None where there is nothing to test: the way is known, or there is none."""
        if not self.ways:
            return None
        running = self._diagnosing()
        return {"locked": self.locked, "blocked": None if running else self._test_blocked(),
                "seen": any((self.info["model"], way) in fantest.SEEN for way in self.ways),
                "at": (self.settings["fan_proof"] or {}).get("at"), "last": self.fan_test and self.fan_test.view()}

    @setting
    async def start_fan_test(self):
        """"started", or why not."""
        why = "unavailable" if not self.ways else "running" if self._diagnosing() or self.bt.running or self.measuring else self._test_blocked()
        if why:
            return why
        testers = [fantest.tester(way, fantest.make(way, self.sys, self._in_use_file(), self._event, self.info["model"]))
                   for way in self.ways]
        self.diag = None
        in_custom = self._test_in_custom if self.power.takes_watts() and self.hand.cycles else None
        self.fan_test = fantest.FanTest(testers, self._see, self._event, asyncio.sleep, in_custom)
        self.diag_task = asyncio.get_running_loop().create_task(self._run_fan_test())
        return "started"

    async def _test_in_custom(self, on):
        """The same watts in Custom mode, and back again."""
        if on:
            watts = {"tdp": self._limit() or self.hand.presets["middle"].watts[0]}
            await asyncio.to_thread(self.power.apply, watts, lambda part: part == "tdp")
            return self.power.mode() == "custom"
        self._give_back.add("tdp")
        await self._put_back()
        return True

    async def _run_fan_test(self):
        test, s = self.fan_test, self.settings
        self._event("fan_test_started", ways=self.ways)
        try:
            for _ in range(fantest.UNDO_S):      # the fan may be ours from an earlier pass
                if not self.fan_ok or self.fan.release():
                    break
                await asyncio.sleep(1)
            if await test.run():
                won = test.passed
                s["fan_proof"] = {"way": won["way"], "speeds": won["speeds"], "custom": won["custom"], "stops": [],
                                  "at": time.strftime("%Y-%m-%d"), "version": own_version(),
                                  **fantest.identity(self.sys.read)}
            elif test.why is None or test.restart:      # nothing disturbed it: this fan does not listen
                s["fan_proof"], s["fan_needs_custom"] = None, False
            self._save()
        except asyncio.CancelledError:
            if any(t["custom"] for t in test.tried):
                self._give_back.add("tdp")
            raise
        except Exception as e:
            decky.logger.exception("fan test error")
            self._event("error", where="fan test", error=f"{type(e).__name__}: {e}")
        finally:
            self._force = True
            self._set_fan()
        await decky.emit("fan_test_done", bool(test.passed), test.restart)

    async def stop_fan_test(self):
        """Not at once: it puts everything back first, and checks that."""
        if self.fan_test and self.fan_test.running:
            self.fan_test.stop = "owner"
        return True

    async def set_full_speed(self, on: bool):
        if not self.ec_ok or self.full_speed is None or (on and self.kid.locked()):
            return False      # switching a roaring fan off is always allowed
        await self._stop_diagnosis()
        if on and self.settings["keep_override_off"]:
            self.settings["keep_override_off"] = False   # asking for it wins
            self._save()
        ok = self.ec.set_full_speed(bool(on))
        self.full_speed = self.ec.full_speed()
        self._event("full_speed", asked=bool(on), now=self.full_speed)
        self.fan.reset(time.monotonic())
        return ok

    @setting
    async def set_profile_value(self, field: str, value, source=None):
        if field not in cfg.PROFILE_KEYS or not self.supported:
            return False
        if field == "tdp":
            lo, hi = self.power.tdp_range()
            value = max(lo, min(hi, int(value)))
        elif field.endswith("GpuFrequency"):
            lo, hi = self.power.gpu_range()
            value = max(lo, min(hi, int(value)))
        elif field == "cpuBoost":
            value = bool(value)
        elif value not in {"gpuMode": GPU_MODES, "cpuMode": CPU_MODES, "powerGovernor": self.power.cpu_options()["governors"],
                           "epp": self.power.cpu_options()["epps"]}[field]:
            return False
        return await self._edit(source, {field: value}, lambda c: c.set_value(field, value))

    @setting
    async def reset_game_profile(self, source=None):
        return await self._edit(source, {"game": "forgotten"}, lambda c: c["profiles"].pop(c.game, None) is not None)

    async def set_running_game(self, appid=None, name=None):
        appid = int(appid) if appid else None
        if appid != self.game["appid"]:
            self.game = {"appid": appid, "name": name}
            self.quiet_until = max(self.quiet_until, time.monotonic() + GAME_SETTLED_S)
            if appid:
                self.stats = self._new_stats()
            self._force = True
            self._event("game", appid=appid)
        return True

    async def reset_stats(self):
        self.stats = self._new_stats()
        return True

    async def on_suspend(self):
        self._event("suspend", rpm=self.rpm, mode=self._mode)
        self.before_sleep = self.ec.snapshot() if self.ec_ok else {}
        await self._stop_diagnosis()
        if self.fan_ok:
            self.fan.suspend(time.monotonic())
        return True

    async def on_resume(self):
        await self._woke_up(time.monotonic())
        return True

    # ------------------------------------------------------------ Kid Mode
    async def kid_setup(self, pin: str):
        """A first or a new PIN."""
        new = not self.kid.on()
        ok = await asyncio.to_thread(self.kid.setup, pin)
        self._event("kid_mode", did="failed" if not ok else "on" if new else "new PIN")
        return ok

    async def kid_unlock(self, secret: str):
        how = await asyncio.to_thread(self.kid.unlock, secret)
        if how != "wait":
            self._event("kid_mode", did=how)
        return {"how": how, **self.kid.view()}

    async def kid_lock(self):
        self.kid.lock()
        return True

    async def kid_off(self):
        ok = self.kid.off()
        if ok:
            self._event("kid_mode", did="off")
        return ok

    # ------------------------------------------------------------ backups
    async def get_backups(self):
        def look():
            return {"places": [{"id": p["id"], "name": p["name"]} for p in self.backups.places()],
                    "backups": self.backups.list()}
        return await asyncio.to_thread(look)

    async def save_backup(self, place: str, name: str):
        """All settings and choices. The PIN is not one of them."""
        done = await asyncio.to_thread(self.backups.save, place, name, copy.deepcopy(self.settings),
                                       own_version())
        self._event("backup", saved=done is not None)
        return done

    @setting
    async def restore_backup(self, place: str, name: str):
        found = await asyncio.to_thread(self.backups.load, place, name)
        if found is None:
            return False
        await self._stop_diagnosis()
        before = self.now
        # Whether the fan needs Custom mode was found out on the other device, if it was another one.
        own = {k: self.settings[k] for k in ("handheld", "invited", "welcomed", "fan_proof", "counted", "counted_version", "tuned", "tuned_on", "developer")}
        self.settings = {**cfg.clean(found), "fan_needs_custom": bool(own["fan_proof"] and own["fan_proof"]["custom"]),
                         "charge_once": False, **own}
        self.saving_stopped = False
        self._save()
        self._event("backup", restored=True)
        if self.source is not None:
            percent = self.sensors.get("battery_pct")
            self._switch(*situation((None, False), self.settings, bool(self._ac), percent), percent, before)
        await asyncio.to_thread(self._hold_charge)
        return True

    @setting
    async def delete_backup(self, place: str, name: str):
        return await asyncio.to_thread(self.backups.delete, place, name)

    # ------------------------------------------------------------ updates
    async def check_update(self, now: bool = False):
        """The panel asks this when it opens. How often GitHub itself is asked: update.due().
        With `now` at once."""
        version, error = own_version(), None
        if update.due(self.update) or now:
            try:
                self.update["latest"] = await asyncio.to_thread(update.latest)
                self.update["failed"] = False
                await asyncio.to_thread(self._look_for_new_apps)
            except update.UpdateError as e:
                error = str(e)
                self.update["failed"] = True
        latest = self.update["latest"]
        available = update.offers(latest, version)
        changes = await asyncio.to_thread(update.changes, version, latest) if now and available else []
        return {"latest": latest, "available": available, "error": error, "changes": changes}

    async def _count(self):
        """Tells how many handhelds of each model have this app, once ever, and which version they
        run, once per version. See counter.py."""
        if not self.settings["counted"] and await asyncio.to_thread(counter.count, self.device["id"]):
            self.settings["counted"] = True
            self._save()
        version = own_version()
        if self.settings["counted_version"] != version and await asyncio.to_thread(counter.count, self.device["id"], version):
            self.settings["counted_version"] = version
            self._save()

    def _look_for_new_apps(self):
        """Offers one of our apps as soon as its first real version is on GitHub."""
        for app in update.OTHERS:
            try:
                if app.key not in self.out and update.parse(update.latest(update.fetcher(app))) >= (1, 0, 0):
                    self.out.append(app.key)
            except update.UpdateError:
                pass      # not there yet, and that is no problem

    async def download_update(self):
        """Downloads and checks the new version. Decky does the installing."""
        return await self._download(update.download, own_version())

    async def check_test_version(self):
        """The newest test version, for the developer page."""
        if self.kid.locked() or not (self.settings["developer"] or update.is_test(own_version())):
            return {"error": "locked"}
        try:
            version, about = await asyncio.to_thread(update.latest_test)
        except update.UpdateError as e:
            return {"error": str(e)}
        return {"version": version, "about": about}

    async def download_version(self, which):
        """"test": the newest test version. "stable": the normal one, also when its number is lower."""
        if self.kid.locked() or which == "test" and not (self.settings["developer"] or update.is_test(own_version())):
            return {"error": "locked"}
        return await (self._download(update.download_test, own_version()) if which == "test" else self._download(update.download, None))

    async def _download(self, download, current):
        if self.bt.running or self.measuring or self.todo or self._off_at is not None:
            return {"error": "testing"}      # the update would end the test
        try:
            r = await asyncio.to_thread(download, RUNTIME, current, decky_name())
        except update.UpdateError as e:
            self._event("update_failed", why=str(e))
            return {"error": str(e)}
        except Exception as e:      # a full disk, for example: say it, and leave a trace
            decky.logger.exception("the update could not be fetched")
            self._event("update_failed", why=type(e).__name__)
            return {"error": "failed"}
        self._event("update_downloaded", version=r["version"])
        self.updating_at = time.monotonic()
        return r

    async def download_sister(self, which="glowy"):
        """The same for one of the other apps, for the first time."""
        if self.kid.locked():
            return {"error": "locked"}
        try:
            r = await asyncio.to_thread(functools.partial(update.download, RUNTIME, None, app=update.APPS[which]))
        except update.UpdateError as e:
            self._event("sister_failed", which=which, why=str(e))
            return {"error": str(e)}
        self._event("sister_downloaded", which=which, version=r["version"])
        return r

    async def _report_data(self):
        ec = self.ec if self.ec_ok else None
        choices = {f"choices, {k}": {n: v for n, v in s.items() if n != "profiles"} if s else "follows the other"
                   for k, s in self.settings["sets"].items()}
        return {
            "device": {**self.info, "app version": own_version(),
                       "recognized as": self.device["name"] if self.supported else "not recognized",
                       "picked by hand": self.device["by_hand"] and f"yes, by itself: {self.device['found'] or 'not recognized'}",
                       "nothing of that one found here": self.hand.unfit,
                       "tried on a real one before": self.device["tested"],
                       "the owner says it works": self.settings["works"]},
            "what the app offers here": self._abilities(),
            "now": {**self.sensors, "fan_rpm": self.rpm, "power_mode": self.power.mode()},
            "what this handheld has": await asyncio.to_thread(anyreport.collect, self.sys.read, self.sys.glob),
            "charging": self._charging(), "battery health": self._health(),
            "battery tests": [", ".join(f"{k} {v}" for k, v in r.items() if k != "at") for r in self.bt.results] or "none",
            "cooling tests": [", ".join(f"{k} {v}" for k, v in r.items() if k != "at") for r in self.ct.results] or "none",
            "fan made for this one": {**self.settings["tuned"], "on": self.settings["tuned_on"]} if self.settings["tuned"] else "none",
            "fan": {**self.fan.view(), "choice": self.now.fan(), "stands still": self.fan_stopped,
                    "switch": ec and ec.switch(), "table": ec and ec.table(),
                    "full_speed_override": ec and ec.full_speed(), "chip_temps": ec and ec.chip_temps(),
                    "chip_state": ec and ec.chip_state(), "chip_thinks_system_is": ec and ec.system_state()},
            "power": {"status": self.power_status, "rails": self.power.rails(), "gpu": self.power.gpu_level(),
                      "charge": self.power.charge_type(), **self.power.cpu_state()},
            "steady watts seen in each mode": {f"{mode}{', plugged in' if ac else ''}": w
                                               for (mode, ac), w in self.seen_watts.items()} or "none",
            "settings": {k: v for k, v in self.settings.items() if k != "sets"},
            "choices in use": "save my game" if self.saving else self.source,
            "changed by the battery saver": self.saver.changed or "nothing",
            **choices,
            "temperatures": system.all_temps(self.sys),
            "background programs": ", ".join(system.helpers(self.sys)) or "none found",
            "controller shortcuts": self.os_mode or "not found",
            "mode SteamOS prefers": self.steamos_mode or "not found in its files",
            "other tools": ", ".join(c["name"] for c in self.conflicts) or "none found",
        }

    def _events(self):
        # Which games somebody plays is nobody's business.
        return [(t, code, {"running": bool(kw.get("appid"))} if code == "game" else kw) for t, code, kw in self.log.read()]

    async def save_report(self):
        """Works on every model, also an unknown one. Nothing is written to the device."""
        now = time.monotonic()
        ec = self.ec if self.ec_ok else None
        data = await self._report_data()
        rows = [(round(now - t), *rest) for t, *rest in self.history]
        extra = self._diagnosis_report() + self._chip_report() if ec or self.diag else []
        if self.fan_test:
            extra.append(("fan test", self.fan_test.report()))
        extra.append(("system log", [anyreport.masked(line) for line in await asyncio.to_thread(system.journal)]))
        events = self._events()
        path = await asyncio.to_thread(system.save_report, decky.DECKY_USER_HOME, data, events, rows, extra)
        self.report_path = path
        return path

    def _diagnosis_report(self):
        if not self.diag:
            return []
        names = "second, stage, rpm, temp, table on, override, system, mode, " + ", ".join(hw.CHIP_TEMPS)
        first = self.diag.snaps.get("firmware", {})
        return [
            ("diagnosis", dump(self.diag.result).splitlines()),
            ("diagnosis log", [names] + [", ".join(map(str, row)) for row in self.diag.log]),
            ("diagnosis: chip bytes that changed, compared with firmware in control", [
                f"{stage}: " + ("; ".join(hw.snapshot_diff(first, snap)) or "nothing")
                for stage, snap in self.diag.snaps.items() if stage != "firmware"]),
        ]

    def _chip_report(self):
        out = [(f"woke up {when}: second, rpm, temp, table on, override, system, mode, " + ", ".join(hw.CHIP_TEMPS),
                [r if isinstance(r, str) else ", ".join(map(str, r)) for r in rows]) for when, rows in self.wakes]
        if self.ec_ok:
            out.append(("chip memory, loud against quiet", self.states.lines(hw.snapshot_diff)))
            snap = self.ec.snapshot()
            out.append(("chip memory now", [f"{off:#x}: " + " ".join(f"{snap[off + i]:3}" for i in range(16))
                                            for off in snap if off % 16 == 0]))
        return out
