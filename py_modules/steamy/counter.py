"""How many handhelds of each model have this app? The app fetches a tiny file from GitHub that is
named after the model, once per installation, and GitHub counts how often each file is fetched.
And which version do they run? A second file, named after the model and the version, is fetched
once by each version, so also after an update.

Nothing else is sent: no name, no account, no serial number. The page "About this app" says so.
Without internet nothing happens, and it is tried again later.

Glowy Lights and Remappy Buttons have it without the versions. The files are made by scripts/count-files.py.
"""

import os
import re
import ssl
import urllib.request

from . import devices, update

RELEASE = "handheld-count"
OTHER = "other"


def models():
    """Every name that can be counted."""
    return [m["id"] for maker in devices.makers() for m in maker["models"]] + [OTHER]


def version_release(version):
    """A release holds at most 1000 files, so 3.7.0 and 3.7.1 share one, and 3.8.0 gets its own."""
    return "version-count-" + ".".join(version.split(".")[:2])


def address(model, version=None):
    model = model if model in models() else OTHER
    release, name = (version_release(version), f"{model}-{version}") if version else (RELEASE, model)
    return f"https://github.com/BryanPuckettGH/{update.OURS.repos[0]}/releases/download/{release}/{name}.txt"


def count(model, version=None, fetch=urllib.request.urlopen):
    """True when it was counted. With a version, that is what is counted."""
    if version is not None and not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return False
    ca = next((c for c in update.CERTIFICATES if os.path.exists(c)), None)
    request = urllib.request.Request(address(model, version), headers={"User-Agent": update.OURS.name})
    try:
        with fetch(request, timeout=20, context=ssl.create_default_context(cafile=ca)) as r:
            return r.read(100).startswith(b"counted")
    except (OSError, ValueError):
        return False
