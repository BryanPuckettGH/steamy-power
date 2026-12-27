"""Updates, without a network. The last test guards the zip that is really shipped."""

import asyncio
import io
import json
import pathlib
import types
import zipfile

import pytest

from steamy import update

ROOT = pathlib.Path(__file__).parent.parent
NEW, OLD = "Steamy Power", "Steamy Legion"
ZIPS = {NEW: (ROOT / "download/SteamyPower.zip").read_bytes(), OLD: (ROOT / "download/SteamyLegion.zip").read_bytes()}
ZIP = ZIPS[NEW]
VERSION = json.loads((ROOT / "package.json").read_text())["version"]


def server(version=VERSION, data=ZIP):
    return lambda path: json.dumps({"version": version}).encode() if path == "package.json" else data


def github(files):
    """`files`: path -> bytes. Everything else is not there."""
    def fetch(path):
        if path not in files:
            raise update.UpdateError("not_found")
        return files[path]
    return fetch


REPO = github({"package.json": json.dumps({"version": VERSION}).encode(), "download/SteamyPower.zip": ZIPS[NEW], "download/SteamyLegion.zip": ZIPS[OLD]})


def rebuilt(change):
    """The real zip with `change(name, bytes)` applied; None drops a file."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(ZIP)) as old, zipfile.ZipFile(out, "w") as new:
        for n in old.namelist():
            r = change(n, old.read(n))
            if r is not None:
                new.writestr(*r)
    return out.getvalue()


def test_versions():
    assert update.newer("1.10.0", "1.9.9") and not update.newer("1.3.0", "1.3.0")
    assert not update.newer("1.4.0-beta", "1.3.0") and not update.newer(None, "1.3.0") and not update.newer("2.0.0", "?")


def test_good_update(tmp_path):
    r = update.download(str(tmp_path), "1.0.0", NEW, server())
    assert r["version"] == VERSION and open(r["path"], "rb").read() == ZIP


@pytest.mark.parametrize("name", [NEW, OLD])
def test_a_copy_is_updated_under_the_name_that_decky_knows(tmp_path, name):
    """Under the other one it would become a second app."""
    r = update.download(str(tmp_path), "1.0.0", name, REPO)
    assert r["name"] == name and open(r["path"], "rb").read() == ZIPS[name]


def test_the_address_before_and_after_the_repository_is_renamed(monkeypatch):
    there, asked = {"steamy-legion"}, []

    def get(repo, path):
        asked.append(repo)
        if repo not in there:
            raise update.UpdateError("not_found")
        return b'{"version": "9.0.0"}'
    monkeypatch.setattr(update, "_get", get)
    assert update.latest() == "9.0.0" and asked == ["steamy-power", "steamy-legion"]
    there.add("steamy-power")
    assert update.latest() == "9.0.0" and asked[2:] == ["steamy-power"]
    there.clear()
    with pytest.raises(update.UpdateError, match="not_found"):
        update.latest()

    def offline(repo, path):
        asked.append(repo)
        raise update.UpdateError("offline")
    monkeypatch.setattr(update, "_get", offline)
    asked.clear()
    with pytest.raises(update.UpdateError, match="offline"):
        update.latest()
    assert len(asked) == 1


@pytest.mark.parametrize("code,current,fetch", [
    ("up_to_date", VERSION, server()),
    ("too_soon", "1.0.0", server(version="99.0.0")),
    ("bad_file", "1.0.0", server(data=ZIP[:5000])),
    ("bad_file", "1.0.0", server(data=ZIPS[OLD])),
    ("bad_file", "1.0.0", server(data=b"<html>")),
    ("bad_file", "1.0.0", server(version="latest")),
    ("bad_file", "1.0.0", server(data=rebuilt(lambda n, b: None if n.endswith("steamy/update.py") else (n, b)))),
    ("bad_file", "1.0.0", server(data=rebuilt(lambda n, b: (n.replace("main.py", "../main.py"), b)))),
    ("bad_file", "1.0.0", server(data=rebuilt(lambda n, b: (n, b.replace(b"Steamy Power", b"Other") if n.endswith("plugin.json") else b)))),
])
def test_bad_updates_never_reach_decky(tmp_path, code, current, fetch):
    with pytest.raises(update.UpdateError, match=code):
        update.download(str(tmp_path), current, NEW, fetch)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", [NEW, OLD])
def test_the_shipped_zips_match_the_source(name):
    """Fails when somebody forgets `pnpm run package`."""
    update.check_zip(ZIPS[name], VERSION, name, "steamy")
    with zipfile.ZipFile(io.BytesIO(ZIPS[name])) as z, zipfile.ZipFile(io.BytesIO(ZIPS[NEW])) as new:
        for f in ("main.py", "package.json", *(str(p.relative_to(ROOT)) for p in (ROOT / "py_modules/steamy").glob("*.py"))):
            assert z.read(f"{name}/{f}") == (ROOT / f).read_bytes(), f
        assert json.loads(z.read(f"{name}/plugin.json")) == {**json.loads((ROOT / "plugin.json").read_text()), "name": name}
        assert z.read(f"{name}/dist/index.js") == new.read(f"{NEW}/dist/index.js")
        assert [n.partition("/")[2] for n in z.namelist()] == [n.partition("/")[2] for n in new.namelist()]


def test_the_page_does_not_have_a_name_built_in():
    """It would call the backend by it, and get no answer from a copy with the other name."""
    with zipfile.ZipFile(io.BytesIO(ZIP)) as z:
        page = z.read(f"{NEW}/dist/index.js").decode()
    assert "import.meta.url" in page and 'const manifest = {"name"' not in page


def app(name, key):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for f in ("main.py", "dist/index.js", f"py_modules/{key}/update.py"):
            z.writestr(f"{name}/{f}", "x")
        z.writestr(f"{name}/plugin.json", json.dumps({"name": name}))
        z.writestr(f"{name}/package.json", '{"version": "1.0.0"}')
    return out.getvalue()


@pytest.mark.parametrize("key,files,name", [
    ("glowy", {"GlowyLegion.zip": "Glowy Legion"}, "Glowy Legion"),       # it has no zip with its new name yet
    ("glowy", {"GlowyLegion.zip": "Glowy Legion", "GlowyLights.zip": "Glowy Lights"}, "Glowy Lights"),
    ("remappy", {"RemappyButtons.zip": "Remappy Buttons"}, "Remappy Buttons"),
    ("remappy", {"RemappyButtons.zip": "Something Else"}, "bad_file"), ("remappy", {}, "not_found")])
def test_another_app_is_checked_the_same_way(tmp_path, key, files, name):
    fetch = github({"package.json": b'{"version": "1.0.0"}', **{f"download/{f}": app(n, key) for f, n in files.items()}})
    if name in ("bad_file", "not_found"):
        with pytest.raises(update.UpdateError, match=name):
            update.download(str(tmp_path), None, fetch=fetch, app=update.APPS[key])
    else:
        r = update.download(str(tmp_path), None, fetch=fetch, app=update.APPS[key])
        assert (r["name"], r["version"]) == (name, "1.0.0") and r["path"].endswith(f"{key}.zip")


def test_which_apps_are_there(tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main.decky, "DECKY_HOME", str(tmp_path))
    assert main.others() == {"glowy": None, "remappy": None}
    for folder, name in {"x": "Glowy Legion", "y": "Remappy Buttons"}.items():
        (tmp_path / "plugins" / folder).mkdir(parents=True)
        (tmp_path / "plugins" / folder / "plugin.json").write_text(json.dumps({"name": name}))
    assert main.others() == {"glowy": True, "remappy": True}
    (tmp_path / "settings").mkdir()
    (tmp_path / "settings/loader.json").write_text('{"disabled_plugins": ["Glowy Legion"]}')
    assert main.others() == {"glowy": False, "remappy": True}


CHANGES = json.loads((ROOT / "changes.json").read_text())


def test_every_version_says_what_changed():
    versions = [v["version"] for v in CHANGES]
    assert versions[0] == VERSION
    assert versions == sorted(versions, key=update.parse, reverse=True) and len(set(versions)) == len(versions)
    assert all(v["changes"] and len(set(v["changes"])) == len(v["changes"]) for v in CHANGES)


def test_changes_of_all_skipped_versions():
    listed = lambda path: json.dumps(CHANGES).encode()
    assert [v["version"] for v in update.changes("1.9.1", "2.1.0", listed)] == ["2.1.0", "2.0.0"]
    assert update.changes(VERSION, VERSION, listed) == []


@pytest.mark.parametrize("data", [b"", b"<html>", b"{}", b"[1]", b'[{"version": "9.0.0"}]', b'[{"version": "9.0.0", "changes": 3}]', b"null"])
def test_a_broken_list_of_changes_does_not_stop_an_update(data):
    assert update.changes("1.0.0", "9.0.0", lambda path: data) == []


def test_no_network_for_the_list():
    def fetch(path):
        raise update.UpdateError("offline")
    assert update.changes("1.0.0", "9.0.0", fetch) == []


def test_a_new_app_is_offered_once_it_is_out(monkeypatch):
    """Without a new version of this one. Nothing about it can spoil the look for updates."""
    import main
    asked, there = [], {"steamy-power": "9.0.0"}

    def get(repo, path):
        asked.append((repo, path))
        if repo not in there:
            raise update.UpdateError("not_found")
        return json.dumps({"version": there[repo]}).encode()
    monkeypatch.setattr(update, "_get", get)

    async def go():
        p = main.Plugin()
        p.update, p.out = {"latest": None, "at": None}, ["glowy"]
        for remappy, out in ((None, ["glowy"]), ("0.9.0", ["glowy"]), ("no number", ["glowy"]), ("1.0.0", ["glowy", "remappy"])):
            there.pop("remappy-buttons", None)
            if remappy:
                there["remappy-buttons"] = remappy
            p.update["at"] = None
            r = await p.check_update()
            assert (r["latest"], r["error"], p.out) == ("9.0.0", None, out)
        asked.clear()
        p.update["at"] = None
        await p.check_update()
        assert asked == [("steamy-power", "package.json")]      # known now, not asked again
    asyncio.run(go())


def test_when_github_is_asked_again(monkeypatch):
    """Every ten minutes, also when it slept in between, and at once after a try without internet."""
    now = [1000.0]
    clocks = []
    monkeypatch.setattr(update.time, "clock_gettime", lambda clock: clocks.append(clock) or now[0])
    seen = {"latest": None, "at": None}
    assert update.due(seen)
    now[0] += update.EVERY_S - 1
    assert not update.due(seen)
    now[0] += 1
    assert update.due(seen) and not update.due(seen)
    seen["failed"] = True
    now[0] += update.RETRY_S
    assert update.due(seen)
    assert set(clocks) == {update.time.CLOCK_BOOTTIME}      # the one that goes on during sleep


@pytest.mark.parametrize("battery, cooling, off_at", [(True, False, None), (False, True, None), (False, False, 5.0)])
def test_no_update_in_the_middle_of_a_test(battery, cooling, off_at):
    import main
    p = main.Plugin()
    p.bt, p.ct, p._off_at = types.SimpleNamespace(running=battery), types.SimpleNamespace(running=cooling), off_at
    p.tune = types.SimpleNamespace(running=False)
    assert asyncio.run(p.download_update()) == {"error": "testing"}
