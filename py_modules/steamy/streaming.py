"""Is a game being streamed to this handheld? Then another computer does the hard work, and
the fewest watts are enough here.

Seen by the program that shows the picture. Steam's own Remote Play starts one for each stream.
The other apps count from when they are opened, because nothing tells from outside whether they
stream already.
"""

import os

PROGRAMS = {"streaming_client",      # Steam Remote Play
            "steamlink",             # the Steam Link app
            "moonlight", "moonlight-qt"}
LOOK_S = 2
SURE_S = 4           # so long before it counts
GONE_S = 15          # a stream that breaks off and comes back is the same one


def running(s):
    for path in s.glob("/proc/[0-9]*/cmdline"):
        if os.path.basename((s.read(path) or "").split("\0")[0]) in PROGRAMS:
            return True
    return False


class Stream:
    def __init__(self):
        self.on = False
        self._changed = None        # since when it looks different from `on`

    def look(self, now, there):
        """"started" or "over", once each."""
        if there == self.on:
            self._changed = None
            return None
        self._changed = now if self._changed is None else self._changed
        if now - self._changed < (SURE_S if there else GONE_S):
            return None
        self.on, self._changed = there, None
        return "started" if there else "over"
