"""Saved settings: what applies always, and one set of choices per power source."""

import copy
import json
import os
import shutil

from .choices import EMPTY, FAN_CHOICES, POWER_OWNERS, SOURCES, SWITCHES
from .fan import CUSTOM, sanitize_steps
from .fantest import clean_proof
from .fantune import clean as clean_tuned
from .power import CPU_MODES, GPU_MODES, POWER, fan_for

DEFAULTS = {
    "keep_override_off": False,
    "fan_needs_custom": False,  # found out by the plugin: see _use_custom_instead
    "charge_limit": False,
    "charge_once": False,       # with the limit on: up to 100 % this one time
    "charge_full": False,       # the opposite, see Power.charge_fully. Never both
    "per_game": True,
    "heat_cap_enabled": False,
    "heat_cap_temp": 88,
    "heat_cap_minutes": 5,
    "alert_enabled": True,
    "alert_temp": 88,
    "switch_by": "charger",     # one of SWITCHES
    "switch_level": 50,
    "save_game": False,         # the lowest of everything when the battery is almost empty
    "save_game_level": 10,
    "battery_warning": True,    # the window in the middle of the screen, see lowbattery.py
    "battery_warning_level": 5,
    "battery_warning_pause": True,
    "charger_notice": True,     # a window when a charger gives too little, see charging.py
    "stream_notice": True,      # a window when a stream starts, see streaming.py
    "save_dim": False,
    "save_wifi": False,
    "save_bluetooth": False,
    "works": None,              # the owner's answer on a handheld nobody tried before
    "handheld": None,           # which one these choices were made on, see _known_handheld
    "fan_proof": None,          # what the fan test found out here, see fantest.py
    "tuned": None,              # fan speeds made for this handheld, see fantune.py
    "tuned_on": False,          # whether "together" uses them
    "counted": False,           # see counter.py
    "counted_version": None,    # the version that was counted last
    "developer": False,         # the page with test versions, see _version_view in main.py
    "invited": None,            # the handheld on which somebody has seen the window about the full diagnostic
    "welcomed": None,           # the handheld on which somebody has seen the welcome window
    # Choices per situation. None: nothing was ever changed there, so "battery" and
    # "charger" follow each other.
    "sets": {source: None for source in SOURCES + ("always",)},
}
BOOLS = {k for k, v in DEFAULTS.items() if isinstance(v, bool)}
RANGES = {"heat_cap_temp": (75, 90), "heat_cap_minutes": (3, 15), "alert_temp": (70, 95),
          "switch_level": (20, 80), "save_game_level": (5, 20),
          "battery_warning_level": (3, 15)}
SET_NAMES = tuple(k for k in EMPTY if k not in ("preset", "steps", "power", "profiles"))
PROFILE_KEYS = ("tdp", "gpuMode", "minGpuFrequency", "maxGpuFrequency", "cpuMode",
                "cpuBoost", "powerGovernor", "epp")

# Versions before 1.7.0 had more fan names and tied power to them.
OLD_FANS = {"silent": "quiet", "cool": "loud", "max": "loud", "auto": "balanced"}
OLD_LINK = {"silent": "indie", "quiet": "indie", "cool": "aaa", "max": "aaa"}


def _upgrade(raw):
    """Settings from before 1.7.0, in the words used since."""
    raw = copy.deepcopy(raw)
    old_owner, old_fan = raw.get("power_owner"), raw.get("preset")
    if old_owner == "linked":
        raw.update(power_owner="app", power=OLD_LINK.get(old_fan, "middle"), sync_fan=old_fan != CUSTOM)
    elif old_owner == "plugin":
        raw.update(power_owner="app", power="own", sync_fan=False)
    raw["preset"] = OLD_FANS.get(old_fan, old_fan)
    profiles = raw.get("profiles")
    for p in profiles.values() if isinstance(profiles, dict) else []:
        if not isinstance(p, dict):
            continue
        fan = p.get("fan")
        if old_owner == "linked" and fan:
            p["power"] = OLD_LINK.get(fan, "middle")
        p["fan"] = OLD_FANS.get(fan, fan)
        p.setdefault("power", None)
        p.setdefault("cpuMode", "manual" if raw.get("cpu_enabled") else "auto")
        if p.get("gpuMode") == "FIXED":
            v = p.get("fixedGpuFrequency", 1750)
            p.update(gpuMode="RANGE", minGpuFrequency=v, maxGpuFrequency=v)
        p.pop("fixedGpuFrequency", None)
    return raw


def _clean_profile(raw):
    """None when it is not one. A restored backup may come from anywhere, and these
    values are written to the device as they are."""
    def word(v):
        return v is None or (isinstance(v, str) and v.replace("_", "").isalpha() and v.isascii())
    whole = all(isinstance(raw.get(k), int) and not isinstance(raw.get(k), bool)
                for k in ("tdp", "minGpuFrequency", "maxGpuFrequency") if k in raw)
    if not whole or "tdp" not in raw or not 0 < raw["tdp"] <= 60:
        return None
    if raw.get("gpuMode", "BALANCE") not in GPU_MODES or raw.get("cpuMode", "auto") not in CPU_MODES:
        return None
    if not all(word(raw.get(k)) for k in ("powerGovernor", "epp")):
        return None
    if not isinstance(raw.get("cpuBoost"), (bool, type(None))):
        return None
    out = {k: raw[k] for k in PROFILE_KEYS if k in raw}
    out["fan"] = raw.get("fan") if raw.get("fan") in FAN_CHOICES else None
    out["power"] = raw.get("power") if raw.get("power") in POWER else None
    return out


def _clean_set(raw):
    s = copy.deepcopy(EMPTY)
    for k, v in EMPTY.items():
        if isinstance(v, bool) and isinstance(raw.get(k), bool):
            s[k] = raw[k]
    for k, allowed in (("power_owner", POWER_OWNERS), ("power", POWER), ("preset", FAN_CHOICES)):
        if raw.get(k) in allowed:
            s[k] = raw[k]
    try:
        s["steps"] = sanitize_steps(raw.get("steps", s["steps"]))
    except (TypeError, ValueError):
        pass
    profiles = raw.get("profiles")
    if isinstance(profiles, dict):
        profiles = {str(k): _clean_profile(v) for k, v in profiles.items() if isinstance(v, dict)}
        s["profiles"] = {k: v for k, v in profiles.items() if v}
    if s["power"] == "own" and s["sync_fan"]:   # possible in 1.7: own watts are now a separate choice
        s.update(sync_fan=False, preset=fan_for("own", s["profiles"].get("default", {}).get("tdp", 15)))
    return s


def _split(raw):
    """Before 2.0 there was one set of choices, with other values for a charger at most."""
    one = _clean_set(_upgrade(raw))
    plugged = one["profiles"].pop("default-ac-power", None)
    if one == EMPTY:
        return {}
    sets = {"battery": one}
    if raw.get("ac_profiles") is True and plugged:
        sets["charger"] = copy.deepcopy(one)
        sets["charger"]["profiles"]["default"] = plugged
    return sets


def clean(raw):
    """Defaults filled in, anything malformed dropped."""
    s = copy.deepcopy(DEFAULTS)
    if not isinstance(raw, dict):
        return s
    for k in BOOLS:
        if isinstance(raw.get(k), bool):
            s[k] = raw[k]
    s["works"] = raw.get("works") if isinstance(raw.get("works"), bool) else None
    for k in ("handheld", "invited", "welcomed", "counted_version"):
        s[k] = raw[k] if isinstance(raw.get(k), str) else None
    s["fan_proof"] = clean_proof(raw.get("fan_proof"))
    s["tuned"] = clean_tuned(raw.get("tuned"))
    s["tuned_on"] = s["tuned_on"] and s["tuned"] is not None      # a new one is used when somebody says so
    for k, (lo, hi) in RANGES.items():
        if isinstance(raw.get(k), (int, float)):
            s[k] = max(lo, min(hi, int(raw[k])))
    s["charge_full"] = s["charge_full"] and not s["charge_limit"]
    s["charge_once"] = s["charge_once"] and s["charge_limit"]
    if raw.get("switch_by") in SWITCHES:
        s["switch_by"] = raw["switch_by"]
    sets = raw.get("sets")
    if isinstance(sets, dict):
        sets = {k: _clean_set(sets[k]) for k in s["sets"] if isinstance(sets.get(k), dict)}
    else:
        sets = _split(raw)
    s["sets"].update(sets)
    return s


def load(path):
    try:
        with open(path) as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return clean(None)


def set_apart(path, test):
    """A test version may do anything to the settings. So its first start keeps a copy of them, and the
    first start of a normal version after it puts that back. True when it did."""
    kept = path + ".before-tests"
    try:
        if test and not os.path.exists(kept) and os.path.exists(path):
            shutil.copy2(path, kept + ".tmp")
            os.replace(kept + ".tmp", kept)
        elif not test and os.path.exists(kept):
            os.replace(kept, path)
            return True
    except OSError:
        pass
    return False


def save(path, s):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(s, f, indent=2)
    os.replace(path + ".tmp", path)
