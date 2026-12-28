"""The recording of a test, and sending it to a pretend mailbox."""

import asyncio
import json

import pytest
from test_fantune import Heat

import main

from steamy import results


RUN = {"at": 1798467121, "ended": "finished", "version": "3.9.0-alpha.1", "sent": False, "rows": [[0, 1]]}


async def settle(h, task):
    for _ in range(60):
        if task.done():
            return
        waiting, h.w.waiting = h.w.waiting, []
        for f in waiting:
            if not f.done():
                f.set_result(None)
        await asyncio.sleep(0.01)
    raise AssertionError("still sending")


def mailbox(monkeypatch, *errors):
    """Reports that arrived. `errors`: what goes wrong before that."""
    got, errors = [], list(errors)

    def post(address, run, model):
        if errors:
            raise results.SendError(errors.pop(0))
        got.append((address, json.loads(results.packed(run)), model))
    monkeypatch.setattr(results, "post", post)
    for name in ("get", "get_test"):
        monkeypatch.setattr(results.update, name, lambda path, name=name: f"https://{name.replace('_', '-')}.example.workers.dev".encode())
    return got


def test_a_test_version_sends_only_when_asked(tmp_path, monkeypatch):
    async def go():
        monkeypatch.setattr(main, "own_version", lambda: "3.9.0-alpha.99")
        h, got = Heat(tmp_path, monkeypatch), mailbox(monkeypatch, *["offline"] * 4)
        p = await h.begin()
        h.w.process(4242, 1, "busy thing")
        await h.run(700, True)
        await h.w.run(15)
        state = await p.results_state()
        assert state["unsent"] == 1 and not state["run"]["sent"] and not state["recording"] and not got
        run = p.recorder.last
        parts = [r[2] for r in run["rows"]]
        assert parts[0] is None and parts[-1] is None and {"rest", "light", "medium", "heavy"} <= set(parts)
        assert run["rows"][0][0] < 0 and all(len(r) == len(results.COLUMNS) for r in run["rows"]) and run["ended"] == "finished"
        assert len(json.dumps(run)) < 200_000
        assert await p.send_results("loud")
        await settle(h, p.sending)
        assert (await p.results_state())["error"] == "offline" and not got
        assert await p.send_results("")
        await settle(h, p.sending)
        state = await p.results_state()
        assert state["run"]["sent"] and not state["unsent"] and state["error"] is None
        assert got[0][0] == "https://get-test.example.workers.dev" and got[0][1]["ended"] == "finished"
        monkeypatch.setattr(p.kid, "locked", lambda: True)
        assert await p.send_results() is False
        await p._unload()
    asyncio.run(go())


def test_daily_use_is_not_recorded(tmp_path, monkeypatch):
    async def go():
        h, got = Heat(tmp_path, monkeypatch), mailbox(monkeypatch)
        p = await h.begin()
        await h.run(700, True)       # the owner's own fan profile
        await h.w.run(15)
        state = await p.results_state()
        assert state["run"] is None and not state["unsent"] and await p.send_results("") is False and not got
        p.agreed = True              # to a diagnostic before it

        async def started():
            return "started"
        monkeypatch.setattr(p, "_start_tune", started)
        assert await p.start_fan_tune() == "started" and not p.agreed
        await p._unload()
    asyncio.run(go())


@pytest.mark.parametrize("runs, sent", [
    ([(True, True)], [0]), ([(True, False)], []), ([(False, True)], []),
    ([(True, False), (True, True)], [0, 1]),        # stopped, and gone on later
    ([(False, True), (True, True)], [1]),        # what a test version left behind waits for its button
])
def test_what_goes_out_by_itself(tmp_path, runs, sent):
    r = results.Recorder(main.hw.Sys(str(tmp_path), log=print), str(tmp_path / "x.json"))
    r.runs = [{**RUN, "at": n, "agreed": agreed, "complete": complete} for n, (agreed, complete) in enumerate(runs)]
    assert [x["at"] for x in r.ready()] == sent


def test_sending_by_itself_tries_again(tmp_path, monkeypatch):
    async def go():
        h, got = Heat(tmp_path, monkeypatch), mailbox(monkeypatch, *["offline"] * 4, "full")
        p = await h.w.start()
        p.recorder.runs = [{**RUN, "agreed": True, "complete": True}]
        seen = []
        now = [main.time.monotonic()]
        for wait in (1, 60, results.AGAIN_S, results.AGAIN_S, results.LATER_S):
            now[0] += wait
            before = p.sending
            p._watch_sending(now[0])
            if p.sending is not before:
                await settle(h, p.sending)
            seen.append((p.sending is not before, len(got)))
        assert [n for _, n in seen] == [0, 0, 0, 0, 1] and [s for s, _ in seen] == [True, False, True, False, True]
        p._watch_sending(now[0] + 10 * results.LATER_S)
        await settle(h, p.sending)
        assert len(got) == 1 and got[0][0] == "https://get.example.workers.dev" and (await p.get_state(None))["diagnostic"]["sent"]
        await p._unload()
    asyncio.run(go())


def test_what_was_sent_gets_small(tmp_path):
    path = str(tmp_path / "x.json")
    with open(path, "w") as f:
        json.dump([{**RUN, "sent": True, "agreed": True}, {**RUN, "sent": True}], f)
    r = results.Recorder(main.hw.Sys(str(tmp_path), log=print), path)
    assert ["rows" in x for x in r.runs] == [False, True]


def test_the_busiest_programs(tmp_path):
    from fakes import put
    s = main.hw.Sys(str(tmp_path), log=print)
    r = results.Recorder(s, str(tmp_path / "x.json"))

    def program(ticks):
        put(tmp_path, "/proc/7/stat", f"7 (a (odd) name) S 1 " + "0 " * 9 + f"{ticks} 0 0 0")
    program(100)
    assert r._programs(0) == []
    program(100 + results.TICKS)
    assert r._programs(5) == [("a (odd) name", 20.0)]


def test_every_test_is_kept_until_it_is_sent(tmp_path):
    path = str(tmp_path / "x.json")
    with open(path, "w") as f:
        json.dump(RUN, f)       # as the first test version left it
    r = results.Recorder(main.hw.Sys(str(tmp_path), log=print), path)
    for begin in (1, 2, 2):      # the last one twice: saved while it went on, and at its end
        r._begin = begin
        r.keep({"version": "3.9.0-alpha.2", "ended": "finished"})
    r.runs[-1]["ended"] = "running"
    r.save()
    r = results.Recorder(r.s, path)
    assert r.last["ended"] == "interrupted"
    assert [x["version"] for x in r.unsent()] == ["3.9.0-alpha.1", "3.9.0-alpha.2", "3.9.0-alpha.2"]
    for x in r.runs:
        x["sent"] = True
    r._begin = 3
    r.keep({"version": "new", "ended": "finished"})
    assert len(r.runs) == 1


def test_the_mailbox(monkeypatch):
    def fetch(answer):
        def get(path):
            if isinstance(answer, Exception):
                raise answer
            return answer
        return get
    assert results.mailbox(fetch(b"https://steamy-mailbox.somebody.workers.dev\n")) == "https://steamy-mailbox.somebody.workers.dev"
    for answer, code in ((b"http://evil.example", "not_set_up"), (results.update.UpdateError("not_found"), "not_set_up"), (results.update.UpdateError("offline"), "offline")):
        with pytest.raises(results.SendError, match=code):
            results.mailbox(fetch(answer))


def test_sent_to_a_real_server():
    import http.server
    import threading
    got, answers = [], [201, 429, 503, 400, 500]

    class Box(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(answers[len(got) - 1])
            self.end_headers()

        def log_message(self, *a):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Box)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    results.post(address, {**RUN, "note": "loud, 23 °C"}, "Jupiter\r\nX: y")
    path, headers, body = got[0]
    assert path == "/report" and headers["X-Steamy-Model"] == "JupiterX: y" and headers["X-Steamy-Version"] == RUN["version"]
    assert body["note"] == "loud, 23 °C" and "sent" not in body
    for code in ("slow_down", "full", "failed", "offline"):
        with pytest.raises(results.SendError, match=code):
            results.post(address, RUN, "x")
    server.shutdown()


def test_too_long_for_the_mailbox():
    run = {**RUN, "numbers": ["x" * 1000] * 1000, "programs": ["x" * 1000] * 1000, "bursts": [1]}
    assert set(json.loads(results.packed(run))) == set(run) - {"sent", "numbers"}
    assert results.readable({"sent": False, "a": {"b": 1}, "rows": [[n, 1] for n in range(100)], "note": "loud"}).splitlines() == [
        "note: loud", "rows:", *(f"  [{n}, 1]" for n in range(6)), "  ... and 94 more like these", "a:", "  b: 1"]
