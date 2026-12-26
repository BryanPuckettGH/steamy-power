"""Conflict detection and the plain-text report."""

import json
import os
import platform
import subprocess
import time

from .anyreport import sensor_name
from .rename import installed

# name -> what it also tries to control
RIVALS = {
    "SimpleDeckyTDP": "power",
    "PowerControl": "fan and power",
    "Legion Center": "fan and power",
    "Legion of Fans": "fan and power",
    "LeGo Decky Toolbox": "fan and power",
    "Panel de Control": "fan and power",
    "Legate": "fan and power",
    "Legion Go 2 Companion": "fan and power",
    "Legion Go S Fan": "the fan",
    "Ally Center": "fan and power",
    "AllyFanControl": "the fan",
    "Claw EX Control": "fan and power",
    "MSI Claw A8 Center": "fan and power",
    "A8Power": "power",
    "Ally Companion": "the fan",
    "Armoury Tweaks": "the fan",
    "X20 Control Center": "power",
    "Legion Go S Control": "fan and power",
    "Legion Decky": "fan and power",
    "ORIGAMI": "fan and power",
    "Fantastic": "the fan",
}


def _norm(name):
    return "".join(c for c in name.lower() if c.isalnum())


def noted(decky_home, names, key):
    """One choice from the settings of another app of ours, or None if it is not installed.
    `names`: all it ever had, the newest first."""
    if installed(decky_home).keys().isdisjoint(names):
        return None
    for name in names:
        try:
            with open(os.path.join(decky_home, "settings", name, "settings.json"), encoding="utf-8") as f:
                return json.load(f).get(key)
        except (OSError, ValueError, AttributeError):
            continue
    return None


def conflicts(s, decky_home):
    """Installed and not disabled in Decky, plus Handheld Daemon if it is running."""
    known = {_norm(k): (k, v) for k, v in RIVALS.items()}
    out = []
    for name, on in installed(decky_home).items():
        if on and _norm(name) in known:
            label, what = known[_norm(name)]
            out.append({"name": label, "controls": what})
    for p in s.glob("/proc/[0-9]*/comm"):
        if s.read(p) == "hhd":
            out.append({"name": "Handheld Daemon", "controls": "fan and power"})
            break
    return out


def device_info(s):
    os_release = dict(line.split("=", 1) for line in (s.read("/etc/os-release") or "").splitlines() if "=" in line)

    def rel(k):
        return os_release.get(k, "").strip('"')
    return {
        "model": s.read("/sys/class/dmi/id/product_name"),
        "bios": s.read("/sys/class/dmi/id/bios_version"),
        "bios_release": s.read("/sys/class/dmi/id/bios_release"),
        "ec_release": s.read("/sys/class/dmi/id/ec_firmware_release"),
        "os": " ".join(x for x in (rel("NAME"), rel("VERSION_ID"), rel("BUILD_ID")) if x) or None,
        "kernel": platform.release(),
        # Lenovo's kernel driver may grow real fan support one day; worth knowing.
        "kernel_fan": bool(s.glob("/sys/class/hwmon/*/pwm1_enable")),
    }


def steamos_default_mode(s, product):
    """The mode SteamOS itself prefers for this model, from its own device files.
    Valve's file for 83E1 says "custom", which is why the light goes purple."""
    for path in s.glob("/usr/share/steamos-manager/devices/*.toml") + s.glob("/usr/share/steamos-manager/*.toml"):
        text = s.read(path) or ""
        if product and f'"{product}"' in text:
            for line in text.splitlines():
                if line.strip().startswith("suggested_default"):
                    return line.split("=", 1)[1].strip().strip('"')
    return None


def all_temps(s):
    out = {}
    for f in s.glob("/sys/class/hwmon/hwmon*/temp*_input"):
        chip = sensor_name(s.read(os.path.dirname(f) + "/name"))
        label = s.read(f.replace("_input", "_label")) or os.path.basename(f)[:-6]
        out[f"{chip} {label}"] = s.num(f, 1000)
    for z in s.glob("/sys/class/thermal/thermal_zone*"):
        out[f"zone {s.read(z + '/type')}"] = s.num(z + "/temp", 1000)
    return out


def helpers(s):
    """Background programs that are known to change fans or power."""
    known = ("hhd", "steamos-manager", "powerstation", "ryzenadj", "tuned", "power-profiles-", "thermald",
             "auto-cpufreq", "tlp")
    return sorted({n for n in (s.read(p) for p in s.glob("/proc/[0-9]*/comm")) if n and n.startswith(known)})


def switch_off():
    """Off, or at least asleep. Which of the two worked, or None. `-i`: whatever asks to wait, a
    battery that is almost empty does not."""
    for what in ("poweroff", "suspend"):
        try:
            if subprocess.run(["systemctl", "-i", what], capture_output=True, timeout=20, env={"PATH": "/usr/bin:/bin"}).returncode == 0:
                return what
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def journal():
    """What the kernel and SteamOS said about power and fans since boot. Only
    matching lines are kept, so nothing unrelated ends up in the report. journalctl
    ignores capitals only while there are none in the pattern."""
    out = []
    for args in (["-k", "-g", "lenovo|gamezone|asus|msi.wmi|steamdeck|platform.profile|thermal|fan|embedded controller|pm: suspend"],
                 ["_COMM=steamos-manager", "-g", "profile|tdp|fan|error"]):
        try:
            r = subprocess.run(["journalctl", "-b", "--no-pager", "-q", "--no-hostname", "-n", "200", *args],
                               capture_output=True, text=True, timeout=10, env={"PATH": "/usr/bin:/bin"})
            # Steam tries to set a GPU clock this driver refuses, dozens of times per boot.
            out += [line[:240] for line in r.stdout.splitlines() if "SetManualGpuClock" not in line]
        except (OSError, subprocess.TimeoutExpired) as e:
            out.append(f"journal not readable: {type(e).__name__}")
    return out


class ChipStates:
    """The last chip snapshot taken while roaring and the last one while quiet. Kept
    on disk, because the two moments can be days apart."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path) as f:
                self.data = {k: {**v, "bytes": {int(o): b for o, b in v["bytes"].items()}}
                             for k, v in json.load(f).items()}
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            self.data = {}

    def keep(self, kind, snapshot, **about):
        if not snapshot:
            return
        self.data[kind] = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), **about, "bytes": snapshot}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w") as f:
                json.dump(self.data, f)
            os.replace(self.path + ".tmp", self.path)
        except OSError:
            pass

    def lines(self, diff):
        out = [f"{k}: " + ", ".join(f"{a}={b}" for a, b in v.items() if a != "bytes") for k, v in self.data.items()]
        if "loud" in self.data and "quiet" in self.data:
            out.append("changed from loud to quiet:")
            out += diff(self.data["loud"]["bytes"], self.data["quiet"]["bytes"]) or ["nothing"]
        else:
            out.append("needs one loud and one quiet moment to compare")
        return out


class History:
    """Events that survive restarts, because this problem comes and goes."""
    MAX_BYTES = 200_000

    def __init__(self, path):
        self.path = path

    def add(self, when, code, kw):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if os.path.exists(self.path) and os.path.getsize(self.path) > self.MAX_BYTES:
                os.replace(self.path, self.path + ".old")
            with open(self.path, "a") as f:
                f.write(json.dumps([round(when), code, kw], default=str) + "\n")
        except OSError:
            pass   # a full disk must never stop the fan loop

    def read(self, limit=400):
        rows = []
        for p in (self.path + ".old", self.path):
            try:
                with open(p) as f:
                    for line in f:
                        try:
                            rows.append(json.loads(line))
                        except ValueError:
                            continue
            except OSError:
                continue
        return rows[-limit:]


def downloads(home):
    """How many downloads keep a Steam Deck in SteamOS's download mode: 0 also where there is
    no such mode, None when there is no answer. Only the signed-in user may ask."""
    name = "com.steampowered.SteamOSManager1"
    try:
        who = os.stat(home)
        r = subprocess.run(["busctl", "--user", "call", name, "/" + name.replace(".", "/"), f"{name}.LowPowerMode1",
                            "ListDownloadModeHandles"], capture_output=True, text=True, timeout=3,
                           user=who.st_uid, group=who.st_gid, extra_groups=[],
                           env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "XDG_RUNTIME_DIR": f"/run/user/{who.st_uid}"})
        if r.returncode:
            return 0 if "nknown" in r.stderr or "not provided" in r.stderr else None
        return int(r.stdout.split()[1])
    except (IndexError, ValueError, OSError, subprocess.SubprocessError):
        return None


def run(*command, timeout=20):
    """What it wrote, or None when it failed. Decky gives its children a library path of its
    own, which breaks system programs: so no environment but the plainest."""
    try:
        r = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env={"PATH": "/usr/bin:/bin"})
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def systemctl(*args):
    return run("systemctl", *args) is not None


def unit(name, *properties):
    """{property: text} of a service, empty when systemd does not answer."""
    text = run("systemctl", "show", name, *(f"--property={p}" for p in properties), timeout=5) or ""
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def save_report(home, *parts):
    """Writes the report to the desktop, and gives it to the person who uses the device."""
    folder = os.path.join(home, "Desktop")
    folder = folder if os.path.isdir(folder) else home
    base = os.path.join(folder, time.strftime("steamy-power-report-%Y%m%d-%H%M%S"))
    text = report(*parts)
    for n in ("", *(f"-{i}" for i in range(2, 100))):      # two in the same second
        path = f"{base}{n}.txt"
        try:
            with open(path, "x") as f:
                f.write(text)
            break
        except FileExistsError:
            continue
    owner = os.stat(home)
    os.chown(path, owner.st_uid, owner.st_gid)
    return path


def report(data, events, history, extra=()):
    out = ["Steamy Power report", time.strftime("%Y-%m-%d %H:%M:%S"), ""]
    for title, section in data.items():
        out.append(f"== {title}")
        if isinstance(section, dict):
            out += [f"{k}: {v}" for k, v in section.items()]
        elif isinstance(section, list):
            out += section
        else:
            out.append(str(section))
        out.append("")
    out.append("== events (oldest first)")
    out += [f"{time.strftime('%m-%d %H:%M:%S', time.localtime(t))} {code} "
            + " ".join(f"{k}={v}" for k, v in kw.items()) for t, code, kw in events]
    for title, lines in extra:
        out += ["", f"== {title}", *lines]
    out += ["", "== last 5 minutes: seconds ago, temperature, fan RPM, requested %, watts"]
    out += [", ".join("-" if v is None else str(v) for v in row) for row in history[::10]]
    return "\n".join(out) + "\n"
