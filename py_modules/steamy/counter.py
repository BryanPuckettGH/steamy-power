"""How many handhelds of each model have this app? The app fetches a tiny file from GitHub that is
named after the model, once per installation, and GitHub counts how often each file is fetched.

Nothing else is sent: no name, no account, no serial number. The page "About this app" says so.
Without internet nothing happens, and it is tried again later.

Used unchanged by Steamy Power, Glowy Lights and Remappy Buttons. The files are made by scripts/count-files.py.
"""

import os
import ssl
import urllib.request

from . import devices, update

RELEASE = "handheld-count"
OTHER = "other"


def models():
    """Every name that can be counted."""
    return [m["id"] for maker in devices.makers() for m in maker["models"]] + [OTHER]


def address(model):
    model = model if model in models() else OTHER
    return f"https://github.com/BryanPuckettGH/{update.OURS.repos[0]}/releases/download/{RELEASE}/{model}.txt"


def count(model, fetch=urllib.request.urlopen):
    """True when it was counted."""
    ca = next((c for c in update.CERTIFICATES if os.path.exists(c)), None)
    request = urllib.request.Request(address(model), headers={"User-Agent": update.OURS.name})
    try:
        with fetch(request, timeout=20, context=ssl.create_default_context(cafile=ca)) as r:
            return r.read(100).startswith(b"counted")
    except (OSError, ValueError):
        return False
