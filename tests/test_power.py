import json

import pytest
from fakes import legion_go, put
from steamy import hw, settings as cfg, system
from steamy.choices import EMPTY, Choices
from steamy.power import HeatCap, Power

GPU = "/sys/class/drm/card0/device/power_dpm_force_performance_level"
GOV = "/sys/devices/system/cpu/cpu1/cpufreq/scaling_governor"


@pytest.fixture
def go(tmp_path):
    s = legion_go(tmp_path / "root")
    return s, Power(s, str(tmp_path / "originals.json"), delay=0)


def only(*parts):
    return lambda p: p in parts


def test_tdp_is_applied_and_put_back(go):
    s, p = go
    prof = dict(p.current_profile(), tdp=40)
    assert p.apply(prof, only("tdp"))
    assert p.mode() == "custom"
    assert p.rails() == {"ppt_pl3_fppt": 40, "ppt_pl2_sppt": 35, "ppt_pl1_spl": 30}
    assert p.restore("tdp") and p.mode() == "balanced"


def test_custom_mode_original_gets_its_watts_back(tmp_path):
    s = legion_go(tmp_path / "root", mode="custom")
    p = Power(s, str(tmp_path / "o.json"), delay=0)
    before = p.rails()
    p.apply(dict(p.current_profile(), tdp=8), only("tdp"))
    p.restore("tdp")
    assert p.mode() == "custom" and p.rails() == before


def test_disabled_parts_are_never_written(go):
    s, p = go
    p.apply(dict(p.current_profile(), tdp=8, gpuMode="BATTERY", cpuMode="max"), only())
    assert s.writes == []


def test_current_profile_changes_nothing_but_the_mode(go):
    s, p = go
    p.apply(p.current_profile(), only("gpu", "cpu"))
    assert p.gpu_level() == "auto" and p.cpu_state()["powerGovernor"] == "powersave"


def test_gpu_and_cpu_round_trip(go):
    s, p = go
    p.apply(dict(p.current_profile(), gpuMode="BATTERY", cpuMode="manual",
                 cpuBoost=False, powerGovernor="performance"), only("gpu", "cpu"))
    assert s.read(GPU) == "low" and s.read(GOV) == "performance"
    p.restore("gpu"), p.restore("cpu")
    assert s.read(GPU) == "auto" and s.read(GOV) == "powersave"
    assert p.cpu_state()["cpuBoost"] and p.originals == {}


def test_threads_that_an_older_version_switched_off_come_back(go):
    s, p = go
    smt = "/sys/devices/system/cpu/smt/control"
    s.write(smt, "off")
    p.apply(dict(p.current_profile(), cpuMode="max", smt=True), only("cpu"))
    assert s.read(smt) == "off"       # somebody else's choice stays
    p.originals["cpu"]["smt"] = True  # as 2.7 wrote it down, and then crashed
    p.apply(dict(p.current_profile(), cpuMode="max", smt=False), only("cpu"))
    assert s.read(smt) == "on"


def test_originals_survive_a_crash_but_not_a_reboot(go, tmp_path):
    s, p = go
    p.apply(dict(p.current_profile(), tdp=8, gpuMode="BATTERY"), only("tdp", "gpu"))
    p2 = Power(s, p.path, delay=0)
    p2.apply(dict(p.current_profile(), tdp=9), only("tdp"))
    assert p2.originals["tdp"]["mode"] == "balanced" and p2.originals["gpu"]["level"] == "auto"
    put(tmp_path / "root", "/proc/sys/kernel/random/boot_id", "boot-2")
    assert set(Power(s, p.path).originals) == {"tdp"}


def test_charge_limit(go):
    s, p = go
    assert p.charge_type() == "Standard"
    p.limit_charge()
    assert p.charge_type() == "Long_Life"
    p.restore("charge")
    assert p.charge_type() == "Standard"


def test_missing_kernel_driver_is_a_failure_not_a_crash(tmp_path):
    s = legion_go(tmp_path / "root")
    s.glob = lambda pattern: []
    p = Power(s, str(tmp_path / "o.json"), delay=0)
    assert p.set_tdp(10) is False and p.set_gpu({}) and s.writes == []


def test_heat_cap():
    h, cap = HeatCap(), None
    for t in range(1, 302):
        cap = h.tick(t, 89, 88, 300, 25)
    assert cap == 22
    for t in range(302, 620):
        cap = h.tick(t, 70, 88, 300, 25)
    assert cap is None
    for t in range(1000, 1007):
        cap = h.tick(t, 93, 88, 300, 25)
    assert cap == 22
    for t in range(1007, 9000):
        cap = h.tick(t, 93, 88, 300, 25)
    assert cap == h.floor


def test_settings_start_off_and_reject_junk():
    d = cfg.clean(None)
    assert not any(d[k] for k in ("charge_limit", "heat_cap_enabled")) and not any(d["sets"].values())
    assert Choices(EMPTY).control() == "off"
    assert cfg.clean({"steps": "x", "preset": "silenziosa", "alert_temp": 500, "profiles": {"a": 1}}) == dict(d, alert_temp=95)
    assert cfg.clean({"sets": {"battery": 5, "charger": {"power": "x", "steps": "x"}, "z": {}}})["sets"] == {
        "battery": None, "charger": EMPTY, "always": None}


def test_conflicts(go, tmp_path):
    s, _ = go
    home = tmp_path / "homebrew"
    for n in ("SimpleDeckyTDP", "Legion of Fans", "LegionGoRemapper"):
        (home / "plugins" / n).mkdir(parents=True)
        (home / "plugins" / n / "plugin.json").write_text(json.dumps({"name": n}))
    (home / "settings").mkdir()
    (home / "settings" / "loader.json").write_text(json.dumps({"disabled_plugins": ["Legion of Fans"]}))
    put(tmp_path / "root", "/proc/77/comm", "hhd")
    assert [c["name"] for c in system.conflicts(s, str(home))] == ["SimpleDeckyTDP", "Handheld Daemon"]


def test_easy_processor_choices(go):
    s, p = go
    base = p.current_profile()
    before = p.cpu_state()
    assert p.apply(dict(base, cpuMode="max"), only("cpu")) and p.cpu_state()["powerGovernor"] == "performance"
    assert p.apply(dict(base, cpuMode="battery"), only("cpu"))
    assert p.cpu_state() == {"cpuBoost": False, "powerGovernor": "powersave", "epp": "power"}
    assert p.matches(dict(base, cpuMode="battery"), only("cpu"))
    assert p.apply(dict(base, cpuMode="auto"), only("cpu")) and p.cpu_state() == before
    assert p.apply(dict(base, gpuMode="MAX"), only("gpu")) and s.read(GPU) == "high"


def now(raw):
    s = cfg.clean(raw)
    assert cfg.clean(s) == s and s["sets"]["charger"] is None     # follows, and today's settings stay as they are
    return s["sets"]["battery"]


def test_settings_from_before_1_7_are_translated():
    old = {"power_owner": "linked", "preset": "cool", "cpu_enabled": True, "profiles": {
        "default": {"tdp": 12, "fan": None, "gpuMode": "FIXED", "fixedGpuFrequency": 1500},
        "730": {"tdp": 12, "fan": "silent", "gpuMode": "BATTERY"}}}
    s = now(old)
    assert (s["power_owner"], s["power"], s["sync_fan"], s["preset"]) == ("app", "aaa", True, "loud")
    d, g = s["profiles"]["default"], s["profiles"]["730"]
    assert (g["power"], g["fan"], d["power"], d["cpuMode"]) == ("indie", "quiet", None, "manual")
    assert d["gpuMode"] == "RANGE" and d["minGpuFrequency"] == d["maxGpuFrequency"] == 1500
    s = now({"power_owner": "plugin", "preset": "max"})
    assert (s["power_owner"], s["power"], s["sync_fan"], s["preset"]) == ("app", "own", False, "loud")


def test_own_watts_in_sync_from_1_7_become_separate():
    s = now({"power_owner": "app", "power": "own", "sync_fan": True, "profiles": {"default": {"tdp": 9}}})
    assert (s["power"], s["sync_fan"], s["preset"]) == ("own", False, "quiet")


def test_charger_values_from_before_2_0_become_a_set():
    old = {"fan_enabled": True, "power_owner": "app", "power": "own", "sync_fan": False, "ac_profiles": True,
           "per_game": False, "profiles": {"default": {"tdp": 9}, "default-ac-power": {"tdp": 28}, "7": {"tdp": 12}}}
    s = cfg.clean(old)
    b, c = s["sets"]["battery"], s["sets"]["charger"]
    assert (b["profiles"]["default"]["tdp"], c["profiles"]["default"]["tdp"], c["power"]) == (9, 28, "own")
    assert set(b["profiles"]) == set(c["profiles"]) == {"default", "7"} and not s["per_game"]
    assert cfg.clean(s) == s
    assert cfg.clean(dict(old, ac_profiles=False))["sets"]["charger"] is None


def test_any_mains_supply_counts_as_plugged_in(go):
    s, _ = go
    base = "/sys/class/power_supply"
    assert not hw.plugged_in(s)
    put(s.root, f"{base}/ADP1/type", "Mains")
    put(s.root, f"{base}/ADP1/online", "1")
    assert hw.plugged_in(s)
    put(s.root, f"{base}/ADP1/online", "0")
    put(s.root, f"{base}/usbc/type", "USB")       # a phone on a cable is no charger
    put(s.root, f"{base}/usbc/online", "1")
    assert not hw.plugged_in(s)


def test_a_charging_battery_counts_as_plugged_in(go):
    s, _ = go
    for status, want in (("Discharging", False), ("Charging", True)):
        put(s.root, "/sys/class/power_supply/BATT/status", status)
        assert hw.read_sensors(s)["ac_online"] is want


def test_the_chip_gets_time_before_the_mode_changes(go, monkeypatch):
    """Otherwise it takes the old watts of Custom after the ones of the new mode, and keeps them."""
    s, p = go
    p.delay = 0.3
    did, rail, mode = [], p._rail_write, p._mode_write
    monkeypatch.setattr("steamy.power.time.sleep", lambda seconds: did.append(seconds))
    monkeypatch.setattr(p, "_rail_write", lambda *a: did.append("watts") or rail(*a))
    monkeypatch.setattr(p, "_mode_write", lambda m: did.append(m) or mode(m))
    assert p.set_tdp(12) and p.mode() == "custom"
    did.clear()
    assert p.set_power("low-power", None) and p.mode() == "low-power"
    at = did.index("low-power")
    assert did[at - 1] == pytest.approx(1.5) and did[at - 2] == "watts" and "watts" not in did[at:]
    did.clear()
    assert p.set_power("balanced", None) and did == ["balanced", 0.3]       # nothing to wait for between two modes
