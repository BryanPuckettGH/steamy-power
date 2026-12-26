"""What the battery and the charger say about themselves. Only reads.

Three different things, and only the first is measured:
- the watts that go into or out of the battery,
- what the charger and the handheld agreed on when it was plugged in. That is the most it
  may give, not what flows through the cable. No file has the latter on a Legion Go,
- how much a full battery still holds, and its charge cycles. The battery keeps count itself.
"""

import os

STANDARD_VOLTS = (5, 9, 12, 15, 20, 28, 36, 48)      # the fixed steps of USB Power Delivery
MOST_AMPS = 5
SURE = 1.0           # watts. Less than this is neither charging nor losing
LOSES = -2.0
SLOW = 10            # watts into the battery. A handheld in use then needs many hours to fill
SPARE = 5            # watts that should be left for the battery
SHORT_BY = 5         # watts below what the maker's charger gives that do not matter
HELD = 8             # percent below a charge limit. Some only charge again when it has sunk a little
CLOSE = 15           # percent below the point where charging stops. A battery may sink there on purpose


def _asked(s, port):
    """The kind of plug that is in use: the file lists all, with the one in brackets."""
    for word in (s.read(f"{port}/usb_type") or "").split():
        if word.startswith("["):
            return word.strip("[]")
    return None


def deal(s):
    """What a charger in one of the USB-C ports has promised, or None if no port tells.
    `watts` is None where the numbers make no sense: some handhelds only report zeros."""
    found = []
    for online in s.glob("/sys/class/power_supply/ucsi*/online"):
        port = os.path.dirname(online)
        kind = _asked(s, port)
        if s.read(online) != "1" or kind is None:
            continue
        volts, amps = s.num(f"{port}/voltage_now", 1_000_000, 2), s.num(f"{port}/current_now", 1_000_000, 2)
        fits = bool(volts and amps) and volts in STANDARD_VOLTS and 0 < amps <= MOST_AMPS
        if kind.startswith("PD"):
            found.append({"kind": "pd", "volts": volts, "amps": amps, "watts": round(volts * amps, 1)} if fits else
                         {"kind": "pd", "volts": None, "amps": None, "watts": None})
        elif fits and volts == 5:
            # Below 1.5 A Linux writes a placeholder: a plain USB plug does not say what it can do.
            sure = amps >= 1.5
            found.append({"kind": "usb", "volts": 5, "amps": amps if sure else None, "watts": volts * amps if sure else None})
    return max(found, key=lambda d: (d["kind"] == "pd", d["watts"] or 0), default=None)


def health(s, bat):
    """How worn the battery is, by its own count."""
    full, design, volts = (s.num(f"{bat}/{n}", 1_000_000, 3) for n in ("energy_full", "energy_full_design", "voltage_min_design"))
    if not (full and design):      # some count in ampere-hours
        full, design = (s.num(f"{bat}/{n}", 1_000_000, 3) for n in ("charge_full", "charge_full_design"))
        whole = [round(v * volts, 1) for v in (full, design)] if full and design and volts else [None, None]
    else:
        whole = [round(full, 1), round(design, 1)]
    share = full / design if full and design else None
    if share is None or not 0.05 < share < 1.5:
        share, whole = None, [None, None]
    cycles = s.int(f"{bat}/cycle_count")
    return {"percent": share and min(100, round(share * 100)), "full_wh": whole[0], "new_wh": whole[1], "volts": volts or None,
            "cycles": cycles if cycles and 0 < cycles < 20000 else None}      # 0 is also written for "does not say"


def why(plugged, flow, percent, status, stops_at, promised, needs):
    """One word for how charging goes. "refused": a USB-C port sees a charger, and the handheld does not
    count as plugged in. An owner of a Legion Go saw that nothing on the screen told them so. `flow`: average watts into the battery, None while it is
    being measured. `needs`: watts of the maker's own charger, 0 if nobody looked it up."""
    if not plugged:
        return "refused" if promised else None
    if flow is None:
        return "measuring"
    weak = promised and (promised["kind"] == "usb" or promised["watts"] and promised["watts"] < needs - SHORT_BY)
    if flow >= SURE:
        return "slow" if weak and flow < SLOW and percent is not None and percent < stops_at - CLOSE else "charges"
    if flow > LOSES:
        held = stops_at - (HELD if stops_at < 100 else 2)
        return "rests" if status == "Full" or percent is not None and percent >= held else "even"
    if promised and promised["kind"] == "usb":
        return "basic"
    if weak:
        return "small"
    if percent is not None and percent >= stops_at - CLOSE:
        return "sinks"
    return "enough" if needs and promised and promised["watts"] else "loses"


def lighter(limit, flow, watts):
    """The choice to offer on a weak charger: (name, watts, whether it should charge then), or None.
    `watts`: {name: steady watts}, from high to low. Nothing is guessed about the charger: what the
    battery loses now is what has to be saved, and a little more."""
    fewer = [(name, w) for name, w in watts.items() if w and (limit is None or w <= limit - 2)]
    if limit is not None and flow is not None:
        for name, w in fewer:
            if w <= limit + flow - SPARE:
                return name, w, True
    return (*fewer[-1], False) if fewer else None
