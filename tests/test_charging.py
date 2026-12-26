"""Charging speed, what a charger promised, a weak one, and the battery's own count."""

import asyncio

import pytest
from fakes import put

import main
from steamy import charging, hw

SUPPLY = "/sys/class/power_supply"
PORT = f"{SUPPLY}/ucsi-source-psy-USBC000:001"
BAT = f"{SUPPLY}/BATT"


def port(root, volts=20, amps=3.25, kind="C [PD] PD_PPS", online=1, name=PORT):
    for k, v in (("type", "USB"), ("usb_type", kind), ("online", online),
                 ("voltage_now", int(volts * 1e6)), ("current_now", int(amps * 1e6))):
        put(root, f"{name}/{k}", v)


def battery(w, percent=50, flow=-13, plugged=False, status=None):
    for k, v in (("type", "Battery"), ("capacity", percent), ("power_now", int(abs(flow) * 1e6)), ("energy_now", 24_000_000),
                 ("status", status or ("Charging" if flow > 0 else "Discharging"))):
        put(w.root, f"{BAT}/{k}", v)
    put(w.root, f"{SUPPLY}/ACAD/online", int(plugged))
    put(w.root, f"{SUPPLY}/ACAD/type", "Mains")


@pytest.fixture
def sent(monkeypatch):
    out = []

    async def emit(*a):
        out.append(a)
    monkeypatch.setattr(main.decky, "emit", emit)
    return out


def notices(sent):
    return [a[1] for a in sent if a[0] == "charger_notice"]


@pytest.mark.parametrize("how, expected", [
    ({}, ("pd", 65)), ({"amps": 5}, ("pd", 100)), ({"amps": 2.25}, ("pd", 45)), ({"volts": 9, "amps": 3}, ("pd", 27)),
    ({"volts": 0, "amps": 0}, ("pd", None)),              # a Legion Go S only gave zeros
    ({"volts": 13.4}, ("pd", None)),                      # a variable range, read as if it were a fixed one
    ({"kind": "[C] PD PD_PPS", "volts": 5, "amps": 3}, ("usb", 15)),
    ({"kind": "[C] PD PD_PPS", "volts": 5, "amps": 0.1}, ("usb", None)),        # Linux writes 0.1 for "no idea"
    ({"online": 0}, None), ({"kind": ""}, None),
])
def test_what_the_charger_promised(tmp_path, how, expected):
    port(tmp_path, **how)
    d = charging.deal(hw.Sys(str(tmp_path), log=print))
    assert (d and (d["kind"], d["watts"])) == expected


def test_the_stronger_of_two_ports(tmp_path):
    port(tmp_path, volts=5, amps=3)
    port(tmp_path, name=PORT[:-1] + "2")
    assert charging.deal(hw.Sys(str(tmp_path), log=print))["watts"] == 65


def test_health(tmp_path):
    s = hw.Sys(str(tmp_path), log=print)
    nothing = {"percent": None, "full_wh": None, "new_wh": None, "volts": None, "cycles": None}
    assert charging.health(s, BAT) == nothing
    for k, v in (("energy_full", 44_300_000), ("energy_full_design", 49_200_000), ("cycle_count", 212)):
        put(tmp_path, f"{BAT}/{k}", v)
    assert charging.health(s, BAT) == {"percent": 90, "full_wh": 44.3, "new_wh": 49.2, "volts": None, "cycles": 212}
    put(tmp_path, f"{BAT}/energy_full", 50_000_000)
    put(tmp_path, f"{BAT}/cycle_count", 0)                 # also written for "does not say"
    assert charging.health(s, BAT) == {"percent": 100, "full_wh": 50.0, "new_wh": 49.2, "volts": None, "cycles": None}
    put(tmp_path, f"{BAT}/energy_full", 1)
    assert charging.health(s, BAT) == nothing
    deck = f"{SUPPLY}/BAT1"                                # counts in ampere-hours
    for k, v in (("charge_full", 4_680_000), ("charge_full_design", 5_200_000), ("voltage_min_design", 7_700_000)):
        put(tmp_path, f"{deck}/{k}", v)
    assert charging.health(s, deck) == {"percent": 90, "full_wh": 36.0, "new_wh": 40.0, "volts": 7.7, "cycles": None}


PD = {"kind": "pd", "watts": 65}
LITTLE = {"kind": "pd", "watts": 27}
USB = {"kind": "usb", "watts": None}


@pytest.mark.parametrize("args, expected", [
    ((False, -13, 50, "Discharging", 100, None, 65), None),
    ((False, -13, 50, "Discharging", 100, LITTLE, 65), "refused"),
    ((True, None, 50, "Charging", 100, PD, 65), "measuring"),
    ((True, 38, 50, "Charging", 100, PD, 65), "charges"),
    ((True, 5, 97, "Charging", 100, LITTLE, 65), "charges"),         # almost full, always slow
    ((True, 5, 50, "Charging", 100, LITTLE, 65), "slow"),
    ((True, 20, 50, "Charging", 100, LITTLE, 65), "charges"),
    ((True, 0, 50, "Not charging", 100, None, 65), "even"),
    ((True, 0, 79, "Not charging", 80, PD, 65), "rests"),
    ((True, 0, 100, "Full", 100, PD, 65), "rests"),
    ((True, -5, 50, "Discharging", 100, USB, 65), "basic"),
    ((True, -5, 50, "Discharging", 100, LITTLE, 65), "small"),
    ((True, -5, 50, "Discharging", 100, PD, 65), "enough"),
    ((True, -5, 50, "Discharging", 100, None, 65), "loses"),
    ((True, -5, 50, "Discharging", 100, PD, 0), "loses"),            # nobody knows what this one needs
    ((True, -5, 90, "Discharging", 100, PD, 65), "sinks"),
])
def test_why(args, expected):
    assert charging.why(*args) == expected


def test_which_choice_is_lighter():
    watts = {"aaa": 20, "middle": 15, "indie": 8}
    assert charging.lighter(30, -4, watts) == ("aaa", 20, True)
    assert charging.lighter(20, -4, watts) == ("indie", 8, True)
    assert charging.lighter(20, -14, watts) == ("indie", 8, False)
    assert charging.lighter(None, -14, watts) == ("indie", 8, False)
    assert charging.lighter(8, -3, watts) is None


def test_a_charger_the_handheld_does_not_count(world, sent):
    """Barely kept alive in the car, and nothing on the screen said so."""
    async def go():
        w = world()
        port(w.root, online=0)
        battery(w)
        p = await w.start()
        await w.run(30)
        assert (await p.get_state())["charging"]["why"] is None and not notices(sent)
        port(w.root, volts=5, amps=3, kind="[C] PD PD_PPS")
        await w.run(15)
        assert not notices(sent)
        await w.run(20)
        [n] = notices(sent)
        assert n["why"] == "refused" and n["deal"]["watts"] == 15 and not n["plugged"]
        await w.run(300)
        assert len(notices(sent)) == 1
        port(w.root, online=0)
        await w.run(10)
        assert (await p.get_state())["charging"]["deal"] is None
        port(w.root, volts=5, amps=3, kind="[C] PD PD_PPS")
        await w.run(40)
        assert len(notices(sent)) == 2                    # plugged in again
        await p._unload()
    asyncio.run(go())


def test_a_port_that_always_says_so_is_not_believed(world, sent):
    async def go():
        w = world()
        port(w.root)
        battery(w)
        p = await w.start()
        await w.run(120)
        assert not notices(sent) and (await p.get_state())["charging"]["deal"] is None
        await p._unload()
    asyncio.run(go())


def test_fewer_watts_until_it_is_unplugged(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        await p.set_game_mode("aaa")
        await w.run(20)
        saved = p.settings["sets"]
        port(w.root, volts=9, amps=2)
        battery(w, flow=-6, plugged=True)
        await w.run(45)
        [n] = notices(sent)
        assert n["why"] == "small" and n["offer"] == {"name": "indie", "watts": 8, "charges": True}
        assert await p.ease()
        await w.run(20)
        assert p.now.power() == "indie" and p.power.mode() == "low-power" and p.settings["sets"] == saved
        assert (await p.get_state())["eased"] == "indie" and not await p.ease()
        port(w.root, online=0)
        battery(w)
        await w.run(20)
        assert p.eased is None and p.now.power() == "aaa" and p.power.mode() == "performance"
        # A choice of one's own ends it too.
        port(w.root, volts=9, amps=2)
        battery(w, flow=-6, plugged=True)
        await w.run(45)
        assert await p.ease() and await p.set_game_mode("middle")
        await w.run(5)
        assert p.eased is None and p.now.power() == "middle"
        await p._unload()
    asyncio.run(go())


def test_nothing_was_controlled_before(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        await w.run(5)
        before = p.power.mode(), p.power.rails()
        port(w.root, volts=9, amps=2)
        battery(w, flow=-6, plugged=True)
        await w.run(45)
        assert await p.ease()
        await w.run(10)
        assert p.power.mode() == "low-power" and "fan" in p.now.parts()
        port(w.root, online=0)
        battery(w)
        await w.run(20)
        assert (p.power.mode(), p.power.rails()) == before and p.now.parts() == set()
        await p._unload()
    asyncio.run(go())


def test_a_good_charger_and_the_switch(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        port(w.root)
        battery(w, flow=40, plugged=True)
        await w.run(120)
        for flow in (-4, 5, -3, 40, -4, 6) * 10:          # it wavers in a big game, that is normal
            battery(w, flow=flow, plugged=True)
            await w.run(4)
        assert not notices(sent)
        assert await p.set_setting("charger_notice", False)
        port(w.root, volts=9, amps=2)
        battery(w, flow=-6, plugged=True)
        await w.run(90)
        assert not notices(sent) and (await p.get_state())["charging"]["why"] == "small"
        await p._unload()
    asyncio.run(go())


def test_just_kept_alive(world, sent):
    async def go():
        w = world()
        battery(w)
        p = await w.start()
        battery(w, flow=0, plugged=True, status="Not charging")
        await w.run(50)
        assert not notices(sent)
        await w.run(30)
        assert [n["why"] for n in notices(sent)] == ["even"]
        await p._unload()
    asyncio.run(go())


def test_the_low_battery_warning_on_a_weak_charger(world, sent):
    async def go():
        w = world()
        battery(w, percent=7, plugged=True, flow=-6)
        p = await w.start()
        await p.set_setting("charger_notice", False)
        await w.run(40)
        assert not [a for a in sent if a[0] == "battery_empty"]
        battery(w, percent=5, plugged=True, flow=-6)
        await w.run(10)
        assert [a for a in sent if a[0] == "battery_empty"]
        said = await p.warning_beat(p.low.number)
        assert not said["plugged"] and said["weak"]
        battery(w, percent=5, plugged=True, flow=40)
        await w.run(30)
        assert (await p.warning_beat(p.low.number) or {"plugged": True})["plugged"]
        await p._unload()
    asyncio.run(go())
