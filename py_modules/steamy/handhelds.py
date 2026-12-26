"""What this app can do on each handheld, and the watts it starts from.

`devices.py` says which handheld it is. This file only picks the way to talk to it
and the starting values. Whether a control is really there is always looked up on
the device itself, and so are its limits. For some handhelds nobody knows for sure how to
steer the fan: there the fan test finds out, see fantest.py.

Only the original Legion Go was ever tried for real. Everything else comes from the
Linux drivers, from SteamOS's own settings program (steamos-manager) and from what
the makers publish. None of it is copied code. Per model: docs/HANDHELDS.md.
"""

from dataclasses import dataclass, replace

LOW = ("low-power", "quiet")       # the same mode: newer kernels renamed it on ASUS devices
MIDDLE = ("balanced",)
HIGH = ("performance",)
CUSTOM = ("custom",)


@dataclass(frozen=True)
class Preset:
    """One of the ready-made choices. `watts` is (steady, short, peak), or None when only
    the maker knows them."""
    modes: tuple              # the first of these that the device has; empty: it has no modes
    watts: tuple
    write: bool = True        # False: the maker's own watts come with the mode, `watts` is only for the text
    plugged: tuple = None     # the maker's watts for this mode on the charger, where they differ


@dataclass(frozen=True)
class Handheld:
    presets: dict                      # indie, middle, aaa
    attributes: str = None             # folder below /sys/class/firmware-attributes
    rails: tuple = ("ppt_pl3_fppt", "ppt_pl2_sppt", "ppt_pl1_spl")   # written in this order
    caps: tuple = None                 # or the graphics driver's limits: (lowest, highest) watts
    profile: str = None                # name of the platform profile driver
    own: tuple = None                  # the mode for someone's own watts; None: that of the nearest preset
    takes_once: bool = False           # a second value while Custom is on can be dropped in silence
    low_battery: int = 0               # at this percent or less the maker holds the watts itself
    least: tuple = ()                  # (steady, short, peak): fewer are not kept, whatever the limits say
    asked_only: bool = False           # the watts files repeat what was last asked for. Picking a mode, the
                                       # charger and sleep change the real ones, and the files do not notice
    stir: bool = False                 # after sleep it can stay at a few watts until it is told other ones
    slow_cure: str = None              # and what frees it when that did not: "plug" the charger, or a "nap"
    insist: bool = True                # False: the system sets other watts for good reasons, so never put
                                       # ours back unless something happened
    download_watts: int = 0            # SteamOS holds these, and a slow fan, while games download with the
                                       # screen off. More would overheat it, so nothing is written then
    fan: str = None                    # "chip": 83E1 only. "curve": hwmon, followed by the device itself
    fan_hwmon: str = None
    fan_points: int = 0
    roars: bool = False                # after sleep its fan can stay at full speed until it is told speeds
    low: int = 5                       # never fewer watts than this
    lights: bool = False               # the power light shows the mode
    cycles: bool = False               # a button steps through the modes, Custom last
    charger: int = 0                   # watts of the charger the maker sells it with, 0 if nobody looked it up
    maker: str = ""
    unfit: bool = False                # picked by hand, and nothing of it is here
    full: bool = True                  # there is something above AAA
    own_to_peak: bool = False          # own watts go up to the peak limit, not just the steady one
    charge_limit: bool = True          # charging can stop earlier, if the battery has a file for it
    charge_zero: bool = False          # there, SteamOS writes 0 for "no limit", and it stops at about 80% instead

    @property
    def fan_follows(self):
        """"Together" also sets the fan. Elsewhere the maker's mode decides about it."""
        return self.fan == "chip"

    @property
    def takes_watts(self):
        return bool(self.attributes or self.caps)


def _lenovo(indie, middle, aaa, plugged=(None, None, None), **more):
    """Lenovo's modes bring their own watts, so only the mode is set for the presets."""
    modes = (LOW, MIDDLE, HIGH)
    presets = {name: Preset(m, (w,), False, p and (p,))
               for name, m, w, p in zip(("indie", "middle", "aaa"), modes, (indie, middle, aaa), plugged)}
    return Handheld(presets, attributes="lenovo-wmi-other-0", profile="lenovo-wmi-gamezone", own=CUSTOM,
                    lights=True, cycles=True, maker="Lenovo", **more)


def _asus(indie, middle, aaa, plugged, attributes="asus-armoury", **more):
    """Here too the modes bring their own watts. Someone's own watts go with the nearest
    mode, so that the fan and the processor suit them."""
    return Handheld(
        {"indie": Preset(LOW, (indie,), False), "middle": Preset(MIDDLE, (middle,), False),
         "aaa": Preset(HIGH, (aaa,), False, (plugged,))},
        attributes=attributes, low=7, asked_only=True, **ASUS, **more)


ASUS = {"profile": "asus-wmi", "fan": "curve", "fan_hwmon": "asus_custom_fan_curve", "fan_points": 8, "maker": "ASUS",
        "charge_zero": True, "slow_cure": "plug", "roars": True}

# Owners of the Claws report that the files take any watts, and that the device then keeps
# its own. So only the maker's three modes, until somebody proves more.
CLAW = Handheld({"indie": Preset(LOW, None, False), "middle": Preset(MIDDLE, None, False), "aaa": Preset(HIGH, None, False)},
                profile="msi-wmi-platform", fan="curve", fan_hwmon="msi_wmi_platform", fan_points=6, maker="MSI", full=False)

KNOWN = {
    "go1": _lenovo(8, 15, 20, fan="chip", own_to_peak=True, charger=65),
    # Measured on a real one by the maker of Legion Go 2 Companion.
    "go2": _lenovo(8, 16, 20, takes_once=True, low_battery=20),
    "gos": _lenovo(10, 15, 25, plugged=(10, 15, 30), takes_once=True, low_battery=20, least=(5, 15, 20), charger=65),
    # The most these two give is what ASUS's own fastest mode already uses.
    "ally": _asus(10, 15, 25, 30, full=False, stir=True),
    "ally_x": _asus(13, 17, 25, 30, full=False, stir=True),
    "xbox_ally_x": _asus(13, 17, 25, 35, stir=True),
    # Two owners measured: its modes work. One of them saw it ignore every watt setting, and the
    # other a charge limit below 100%. So neither is offered.
    "xbox_ally_x20": _asus(13, 18, 25, 34, attributes=None, full=False, charge_limit=False, stir=True),
    # No firmware attributes on this one: SteamOS uses the graphics driver, in performance mode.
    "xbox_ally": Handheld({"indie": Preset(HIGH, (6,)), "middle": Preset(HIGH, (15,)), "aaa": Preset(HIGH, (20,))},
                          caps=(4, 20), low=4, own=HIGH, full=False, **ASUS),
    "deck_lcd": Handheld({"indie": Preset((), (6,)), "middle": Preset((), (10,)), "aaa": Preset((), (15,))},
                         caps=(3, 15), low=3, insist=False, download_watts=6, slow_cure="nap", full=False,
                         charger=45, maker="Valve"),
    "zotac_zone": Handheld({"indie": Preset(CUSTOM, (8, 12, 15)), "middle": Preset(CUSTOM, (15, 20, 24)),
                            "aaa": Preset(CUSTOM, (22, 28, 28))},
                           attributes="zotac_zone_platform", profile="zotac_zone_platform", own=CUSTOM, low=8,
                           maker="Zotac"),
}
KNOWN["deck_oled"] = KNOWN["deck_lcd"]
KNOWN.update(dict.fromkeys(("claw_a1m", "claw_7", "claw_8", "claw_a8", "claw_8_ex"), CLAW))
# Recognized, but Linux has no way to set their watts. Graphics, processor, battery and alerts work.
SHOWN = Handheld({}, full=False)
# Not recognized: nothing is ever written.
UNKNOWN = Handheld({}, full=False)


def find(who, s):
    """The entry for what devices.detect returned. A pick by hand can be wrong, or right on a
    device with a changed BIOS. So then only what is found here is used, and never the fan
    chip of the Legion Go: that is steered through memory that means something else elsewhere."""
    if who["id"] is None:
        return UNKNOWN
    hand = KNOWN.get(who["id"], SHOWN)
    if not who["by_hand"] or not hand.presets:
        return hand
    if not _has_parts_of(hand, s):
        return replace(SHOWN, maker=hand.maker, unfit=True)
    return replace(hand, fan=None) if hand.fan == "chip" else hand


def _has_parts_of(hand, s):
    """Whether Linux found something here that it finds on devices of this maker only."""
    return (bool(hand.attributes) and s.exists(f"/sys/class/firmware-attributes/{hand.attributes}")
            or bool(hand.profile) and any(s.read(f"{p}/name") == hand.profile for p in s.glob("/sys/class/platform-profile/*"))
            or bool(hand.fan_hwmon) and s.hwmon(hand.fan_hwmon) is not None
            or hand.maker == "Valve" and s.hwmon("steamdeck_hwmon") is not None)
