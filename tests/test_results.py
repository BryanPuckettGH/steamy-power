"""The recording of a test, and sending it with a pretend GitHub."""

import asyncio
import base64
import json
import os

import pytest
from test_fantune import Heat

import main

from steamy import results


class GitHub:
    """Answers as the documentation says."""

    def __init__(self, *polls, put=201, expires=28800):
        self.polls, self.put, self.expires, self.seen = list(polls), put, expires, []

    def tokens(self, name):
        return {"access_token": name, "refresh_token": f"{name}-next", "expires_in": self.expires}

    def __call__(self, method, url, data=None, key=None):
        self.seen.append((method, url, data, key))
        if url.endswith("/device/code"):
            return 200, {"device_code": "d", "user_code": "WDJB-MJHT", "interval": 5, "expires_in": 900}
        if url.endswith("/access_token"):
            if data["grant_type"] == "refresh_token":
                return (200, self.tokens("second")) if data["refresh_token"] == "first-next" else (200, {"error": "bad_refresh_token"})
            error = self.polls.pop(0) if self.polls else None
            return 200, {"error": error} if error else self.tokens("first")
        return self.put, {}


@pytest.fixture(autouse=True)
def client(monkeypatch):
    monkeypatch.setattr(results, "CLIENT_ID", "Iv1.test")


RUN = {"at": 1798467121, "version": "3.9.0-alpha.1", "sent": False, "rows": [[0, 1]]}


def sender(tmp_path, github, now=(1000.0,)):
    now = list(now)
    s = results.Sender(str(tmp_path / "key.json"), github, lambda: now[0])
    return s, now


def test_sign_in_once_then_send(tmp_path):
    github = GitHub("authorization_pending", "slow_down")
    s, now = sender(tmp_path, github)
    with pytest.raises(results.SendError, match="sign_in"):
        s.send(RUN)
    s.begin()
    assert s.code == "WDJB-MJHT" and [s.poll(), s.poll(), s.poll()] == [5, 10, None] and s.code is None
    assert os.stat(s.path).st_mode & 0o777 == 0o600
    s, now = sender(tmp_path, github)        # after a restart
    s.send(RUN)
    method, url, data, key = github.seen[-1]
    assert method == "PUT" and key == "first" and url.startswith("https://api.github.com/repos/BryanPuckettGH/steamy-results/contents/runs/2026-")
    assert json.loads(base64.b64decode(data["content"])) == {k: v for k, v in RUN.items() if k != "sent"}
    now[0] += 9 * 3600
    s.send(RUN)
    assert github.seen[-1][3] == "second"
    now[0] += 9 * 3600
    with pytest.raises(results.SendError, match="sign_in"):
        s.send(RUN)
    assert s.key is None and not os.path.exists(s.path)


@pytest.mark.parametrize("error, code", [("access_denied", "refused"), ("expired_token", "too_late"), ("device_flow_disabled", "no_code")])
def test_no_sign_in(tmp_path, error, code):
    s, _ = sender(tmp_path, GitHub(error))
    s.begin()
    with pytest.raises(results.SendError, match=code):
        s.poll()
    assert s.code is None and s.key is None


@pytest.mark.parametrize("status, code", [(401, "sign_in"), (404, "no_access"), (403, "no_access"), (500, "offline"), (400, "failed"), (422, None)])
def test_what_github_says(tmp_path, status, code):
    s, _ = sender(tmp_path, GitHub(put=status))
    s.begin()
    s.poll()
    if code is None:
        return s.send(RUN)
    with pytest.raises(results.SendError, match=code):
        s.send(RUN)


def test_a_whole_run_is_recorded_and_sent(tmp_path, monkeypatch):
    async def go():
        h = Heat(tmp_path, monkeypatch)
        github = GitHub()
        p = await h.begin()
        p.sender.ask = github
        h.w.process(4242, 1, "busy thing")
        assert (await p.results_state())["recording"] is False or p.recorder.on
        await h.run(700, True)
        await h.w.run(15)
        state = await p.results_state()
        assert state["run"]["ended"] == "finished" and not state["run"]["sent"] and not state["recording"]
        run = p.recorder.last
        parts = [r[1] for r in run["rows"]]
        assert parts[0] is None and parts[-1] is None and {"rest", "light", "medium", "heavy"} <= set(parts)
        assert run["rows"][0][0] < 0 and all(len(r) == len(results.COLUMNS) for r in run["rows"]) and run["points"] and run["result"]
        assert len(json.dumps(run)) < 200_000
        assert await p.send_results()
        for _ in range(60):
            if p.sending.done():
                break
            waiting, h.w.waiting = h.w.waiting, []
            for f in waiting:
                if not f.done():
                    f.set_result(None)
            await asyncio.sleep(0.01)
        state = await p.results_state()
        assert state["run"]["sent"] and state["signed_in"] and state["error"] is None
        assert json.loads(base64.b64decode(github.seen[-1][2]["content"]))["ended"] == "finished"
        assert await p.forget_sender() and not (await p.results_state())["signed_in"]
        monkeypatch.setattr(p.kid, "locked", lambda: True)
        assert await p.send_results() is False
        await p._unload()
    asyncio.run(go())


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
