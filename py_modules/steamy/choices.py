"""What was picked for one situation: on battery or plugged in, a full or a low
battery, or simply always.

Only data. Nothing here touches the hardware, so choices that are not in use can be
edited in the same way as those that are.
"""

from .fan import CUSTOM, PRESETS, sanitize_steps
from .fantune import TUNED
from .power import CPU_MODES, GPU_MODES, POWER, fan_for, nearest

# "battery" also holds the choices for a low battery, and "charger" those for a high one.
SOURCES = ("battery", "charger")
SWITCHES = ("same", "charger", "level")   # what decides between them
POWER_OWNERS = ("steamos", "app")
FAN_CHOICES = tuple(PRESETS) + (CUSTOM, TUNED)
CONTROLS = ("together", "separate", "off")
# A fresh install changes nothing: every control starts off.
EMPTY = {
    "fan_enabled": False,
    "preset": "quiet",
    "steps": PRESETS["quiet"],
    "power_owner": "steamos",   # or "app"
    "power": "middle",          # one of POWER, used while power_owner is "app"
    "sync_fan": True,           # the fan speed follows the power choice
    "gpu_enabled": False,
    "cpu_enabled": False,
    "profiles": {},             # per game, and "default"
}

# "Save my game": the lowest of everything, whatever was picked.
SAVING = {**EMPTY, "fan_enabled": True, "power_owner": "app", "power": "indie"}


def easing(power):
    """Fewer watts for as long as a weak charger is in. Nobody's own choices are changed."""
    return {**EMPTY, "fan_enabled": True, "power_owner": "app", "power": power}


LEVEL_BACK = 3      # percent above the limit before it switches back
SAVING_BACK = 5


def situation(before, s, plugged, percent):
    """(which choices, saving) for this charger and battery. `before` is the last
    answer, so that a battery near a limit does not switch back and forth."""
    was, saving = before
    if s["switch_by"] == "same":
        which = "always"
    elif s["switch_by"] == "charger":
        which = SOURCES[plugged]
    elif plugged or percent is None:
        which = "charger"
    else:
        which = "battery" if percent <= s["switch_level"] + (LEVEL_BACK if was == "battery" else 0) else "charger"
    saving = (s["save_game"] and not plugged and percent is not None
              and percent <= s["save_game_level"] + (SAVING_BACK if saving else 0))
    return which, saving


class Choices:
    """`game` is the running game's key, or None. `in_force` gives the values the
    device uses now: a new profile starts from those, so switching something on
    changes nothing by itself. `fan_follows`: "together" also sets the fan. Without
    it, the maker's mode that comes with a choice decides about the fan. `tuned`: there are fan
    speeds made for this handheld, see fantune.py. `tuned_on`: "together" uses them for every choice."""

    def __init__(self, data, game=None, in_force=dict, fan_follows=True, tuned=False, tuned_on=False):
        self.data, self.game, self.in_force, self.fan_follows = data, game, in_force, fan_follows
        self.tuned, self.tuned_on = tuned, tuned and tuned_on

    def __getitem__(self, name):
        return self.data[name]

    # ------------------------------------------------------------ reading
    def profile(self):
        """(key, profile)"""
        profiles = self.data["profiles"]
        if self.game in profiles:
            return self.game, profiles[self.game]
        return "default", profiles.get("default") or self.in_force()

    def control(self):
        """The answer to the first question in the panel."""
        if self["fan_enabled"] and self["power_owner"] == "app" and self["sync_fan"]:
            return "together"
        used = self["fan_enabled"] or self["power_owner"] == "app" or self["gpu_enabled"] or self["cpu_enabled"]
        return "separate" if used else "off"

    def power(self):
        own = self["profiles"].get(self.game) or {}
        choice = own["power"] if own.get("power") in POWER else self["power"]
        if choice == "own" and self.control() == "together":   # a game saved while they were separate
            return nearest(self.profile()[1]["tdp"])
        return choice

    def fan(self):
        own = self["profiles"].get(self.game) or {}
        if self["power_owner"] == "app" and self["sync_fan"]:
            return TUNED if self.tuned_on else fan_for(self.power(), self.profile()[1]["tdp"])
        fan = own["fan"] if own.get("fan") in FAN_CHOICES else self["preset"]
        return "balanced" if fan == TUNED and not self.tuned else fan

    def game_mode(self):
        """The row to mark on the main screen, or None for a mix of settings."""
        if self["power_owner"] == "app":
            return self.power()
        return None if self["fan_enabled"] else "off"

    def drives_fan(self):
        return self["fan_enabled"] and (self.fan_follows or self.control() != "together")

    def parts(self):
        """What Steamy Power controls with these choices."""
        parts = {"fan"} if self.drives_fan() else set()
        if self["power_owner"] == "app":
            parts.add("tdp")
        if self.control() != "together":   # there, one choice decides everything
            parts |= {p for p in ("gpu", "cpu") if self[f"{p}_enabled"]}
        return parts

    def fan_part(self):
        """Everything here that decides what is asked of the fan."""
        return self.drives_fan(), self.fan(), self["steps"], self.power()

    # ------------------------------------------------------------ changing
    # Each returns False when the value makes no sense, and nothing is saved then.
    def set(self, name, value):
        if name == "power_owner":
            if value not in POWER_OWNERS:
                return False
        else:
            value = bool(value)
        if name in ("gpu_enabled", "cpu_enabled", "power_owner") and value not in (False, "steamos"):
            self["profiles"].setdefault("default", self.in_force())
        if name == "sync_fan" and not value:
            self.data["preset"] = self.fan()   # start from the speed in force
            if not self.fan_follows and self.control() == "together":
                self.data["fan_enabled"] = False
        self.data[name] = value
        return True

    def own_profile(self):
        """The profile that edits go to: the running game's (created on its first
        change) or the default."""
        key = self.game or "default"
        if key not in self["profiles"]:
            self["profiles"][key] = dict(self.profile()[1], fan=None, power=None)
        return self["profiles"][key]

    def set_control(self, how):
        if how not in CONTROLS:
            return False
        if how == "off":
            for name in ("fan_enabled", "gpu_enabled", "cpu_enabled"):
                self.set(name, False)
            return self.set("power_owner", "steamos")
        if how == "together" or self.control() == "off":
            self.set("power_owner", "app")
            self.set("fan_enabled", self.fan_follows or how == "together")
        if self["sync_fan"] != (how == "together"):
            self.set("sync_fan", how == "together")
        return True

    def choose_power(self, name):
        """While a game runs, the choice is remembered for that game."""
        if self.game:
            self.own_profile()["power"] = name
        else:
            self.data["power"] = name
        return True

    def set_game_mode(self, name):
        """One choice for power, light and fan."""
        if name == "off":
            return self.set_control("off")
        if name == "own" or self.control() == "separate":
            return self.set_power(name)
        return name in POWER and self.set_control("together") and self.choose_power(name)

    def set_power(self, name):
        """Only the power. "steamos" leaves it to SteamOS."""
        if name != "steamos" and name not in POWER:
            return False
        if self["sync_fan"]:
            self.set("sync_fan", False)
        if name == "steamos":
            return self.set("power_owner", "steamos")
        return self.set("power_owner", "app") and self.choose_power(name)

    def set_fan(self, name):
        """Only the fan speed. "device" leaves it to the Legion Go."""
        if name != "device" and name not in FAN_CHOICES:
            return False
        if self["sync_fan"]:
            self.set("sync_fan", False)
        if name == "device":
            return self.set("fan_enabled", False)
        if self.game:
            self.own_profile()["fan"] = name
        else:
            self.data["preset"] = name
        return self.set("fan_enabled", True)

    def set_steps(self, steps):
        self.data["steps"] = sanitize_steps(steps)
        return True

    def set_engine(self, part, value):
        """Graphics ("gpu") or processor ("cpu")."""
        field, modes = {"gpu": ("gpuMode", GPU_MODES), "cpu": ("cpuMode", CPU_MODES)}.get(part, (None, ()))
        if value not in modes or self.control() == "together":
            return False
        if not self[f"{part}_enabled"]:
            if value in ("BALANCE", "auto"):
                return True
            self.set(f"{part}_enabled", True)
        return self.set_value(field, value)

    def set_value(self, field, value):
        p = self.own_profile()
        if field == "cpuMode" and value == "manual":
            now = self.in_force()
            p.update({k: now[k] for k in ("cpuBoost", "powerGovernor", "epp") if k in now})
        p[field] = value
        if field == "minGpuFrequency":
            p["maxGpuFrequency"] = max(p["maxGpuFrequency"], value)
        elif field == "maxGpuFrequency":
            p["minGpuFrequency"] = min(p["minGpuFrequency"], value)
        return True
