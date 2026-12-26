"""The local web server: who may ask, what it refuses, and what each route does. Runs on 127.0.0.1 only."""
import asyncio
import io
import json
import re

import pytest
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from yarl import URL

from conftest import TOKEN, StubDeck, free_port, key, make_config, make_wav, pages, until
from soundboard import UserError, __version__, config, layout, library, plugins, server, supervisor, windows

pytestmark = pytest.mark.usefixtures("speakers")

LAYOUT = pages({"1": key("sound", "Rain", files="ding.wav", mode="loop"), "2": key("page", page="next"),
                "3": key("sound", "Oops", files="gone.wav")}, {}, side={"1": key("page-name")})


def serve(scenario, drawn=False):
    """Run `scenario(client, server)` against a real server with pretend speakers and no deck."""
    async def main():
        port = free_port()
        cfg = make_config(port=port, layout="test")
        config.save(cfg)
        layout.save("test", LAYOUT)
        make_wav(library.SOUNDS / "ding.wav")
        app = server.Server(cfg, StubDeck())
        client = TestClient(TestServer(app.app, port=port), headers={"X-Token": TOKEN})
        await client.start_server()
        try:
            if drawn:
                await app.board.start()
                await until(lambda: len(app.board.pictures) == 18)
            await asyncio.wait_for(scenario(client, app), 10)
        finally:
            await client.close()
            await app.board.stop()

    asyncio.run(main())


async def ask(client, method, path, body=None, status=200, **more):
    if body is not None:
        more["data" if isinstance(body, (bytes, str)) else "json"] = body
    async with client.request(method, path, **more) as reply:
        data = await reply.read()
        assert reply.status == status, (reply.status, data[:300])
        if reply.content_type == "application/json":
            return json.loads(data)
        return data


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))


# ---- who may ask -------------------------------------------------------------------------------------------------------
def every_route(app):
    for route in app.router.routes():
        path = re.sub(r"\{[^}]+\}", "x", route.resource.canonical)
        yield route.method, path


def test_every_route_needs_the_token_and_the_right_host():
    async def scenario(client, srv):
        routes = list(every_route(srv.app))
        assert len(routes) > 25
        before = files(layout.LAYOUTS), config.FILE.read_bytes()
        for method, path in routes:
            for host in ("evil.example", f"evil.example:{srv.port}", "127.0.0.1", f"127.0.0.1:{srv.port + 1}", ""):
                async with client.request(method, path, headers={"Host": host}) as reply:
                    assert reply.status == 403, (method, path, host)
            if path in ("/", "/status"):
                continue
            for token in ({}, {"X-Token": ""}, {"X-Token": TOKEN[:-1]}, {"X-Token": TOKEN + "x"}, {"X-Token": "é"}):
                client.session.headers.pop("X-Token", None)
                async with client.request(method, path, headers=token) as reply:
                    assert reply.status == 403, (method, path, token)
                    assert TOKEN.encode() not in await reply.read()
        assert not srv.quitting.is_set() and not srv.board.player.jobs
        assert (files(layout.LAYOUTS), config.FILE.read_bytes()) == before

    serve(scenario)


def test_the_page_and_status_need_no_token_and_give_nothing_away():
    async def scenario(client, srv):
        client.session.headers.pop("X-Token")
        for host in (f"localhost:{srv.port}", f"LOCALHOST:{srv.port}", f"127.0.0.1:{srv.port}"):
            reply = await ask(client, "GET", "/status?nonce=abc", headers={"Host": host})
            assert reply == {"app": "streamdock-soundboard", "version": __version__, "proof": config.proof(TOKEN, "abc")}
            assert TOKEN not in str(reply) and config.proof(TOKEN, "abd") != reply["proof"]
        async with client.get("/") as page:
            text = await page.text()
            assert page.status == 200 and TOKEN not in text and "<html" in text.lower()
            policy = page.headers["Content-Security-Policy"]
            for rule in ("default-src 'none'", "connect-src 'self'", "frame-ancestors 'none'", "form-action 'none'",
                         "base-uri 'none'"):
                assert rule in policy
            assert "http" not in policy and "*" not in policy
            assert page.headers["X-Frame-Options"] == "DENY" and page.headers["Referrer-Policy"] == "no-referrer"

    serve(scenario)


@pytest.mark.parametrize("method, path, status", [
    ("GET", "/api/state", 200), ("GET", "/api/nothing", 404), ("PATCH", "/api/state", 405),
    ("OPTIONS", "/api/keys", 405), ("GET", "/api/layouts/none", 400), ("GET", "/", 200),
])
def test_every_reply_has_the_security_headers_and_no_cors(method, path, status):
    async def scenario(client, _srv):
        origin = {"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"}
        for extra in ({}, {"X-Token": "wrong"}, {"Host": "evil.example"}):
            async with client.request(method, path, headers={**origin, **extra}) as reply:
                if not extra:
                    assert reply.status == status
                    if status >= 400:
                        assert (await reply.json())["error"]
                assert reply.headers["Cache-Control"] == "no-store"
                assert reply.headers["X-Content-Type-Options"] == "nosniff"
                assert reply.headers["Cross-Origin-Resource-Policy"] == "same-origin"
                assert not [h for h in reply.headers if h.lower().startswith("access-control")]

    serve(scenario)


def test_an_unexpected_error_is_a_500_in_json(monkeypatch):
    monkeypatch.setattr(library, "scan", lambda: 1 / 0)

    async def scenario(client, _srv):
        assert "ZeroDivisionError" in (await ask(client, "GET", "/api/library", status=500))["error"]

    serve(scenario)


# ---- path tricks -------------------------------------------------------------------------------------------------------
TRICKS = ["..%2fconfig.json", "%2e%2e%2fconfig.json", "%2e%2e/config.json", "..%5cconfig.json", "a/%2e%2e/%2e%2e/config.json",
          "%2fetc%2fx.wav", "C:%2fx.wav", "%2f%2fserver%2fshare%2fx.wav", "%5c%5cserver%5cshare%5cx.wav", "..%2fx.wav"]


@pytest.mark.parametrize("trick", TRICKS)
def test_nothing_outside_the_folders_can_be_read_or_written(tmp_path, trick):
    make_wav(tmp_path / "x.wav")
    Image.new("RGB", (8, 8)).save(tmp_path / "secret.png")

    async def scenario(client, srv):
        before = files(tmp_path)
        for method in ("GET", "PUT"):
            for base in ("/api/sounds/", "/api/icons/", "/api/layouts/"):
                url = URL(f"http://127.0.0.1:{srv.port}{base}{trick}", encoded=True)
                async with client.session.request(method, url, data=b'{"data": {}}') as reply:
                    body = await reply.read()
                    assert reply.status in (400, 403, 404, 405), (method, base, reply.status, body[:200])
                    assert TOKEN.encode() not in body and b"RIFF" not in body
        for path in ("/api/icons/..%2fsecret", "/api/icons/..%5csecret.png", "/api/layouts/..%2fconfig"):
            url = URL(f"http://127.0.0.1:{srv.port}{path}", encoded=True)
            async with client.session.get(url) as reply:
                assert reply.status in (400, 404), (path, reply.status)
        assert files(tmp_path) == before

    serve(scenario)


# ---- sounds and icons --------------------------------------------------------------------------------------------------
def test_sounds_can_be_added_and_fetched_but_never_overwritten():
    async def scenario(client, _srv):
        content = (library.SOUNDS / "ding.wav").read_bytes()
        reply = await ask(client, "PUT", "/api/sounds/new%20folder/caf%C3%A9.wav", content)
        assert reply == {"file": "new folder/café.wav"}
        assert await ask(client, "GET", "/api/sounds/new%20folder/caf%C3%A9.wav") == content
        assert "already" in (await ask(client, "PUT", "/api/sounds/ding.wav", b"x", status=409))["error"]
        await ask(client, "PUT", "/api/sounds/DING.wav", b"x", status=409)
        assert (library.SOUNDS / "ding.wav").read_bytes() == content
        listed = await ask(client, "GET", "/api/library")
        assert [s["file"] for s in listed["sounds"]] == ["ding.wav", "new folder/café.wav"]
        assert listed["icons"] == ["rain", "speaker"] and listed["speakers"] == ["Kitchen", "Office"]
        await ask(client, "GET", "/api/sounds/none.wav", status=404)
        (library.SOUNDS / "notes.txt").write_text("x")
        await ask(client, "GET", "/api/sounds/notes.txt", status=404)

    serve(scenario)


@pytest.mark.parametrize("name, content", [
    ("bad.wav", b"not audio"), ("empty.wav", b""), ("x.exe", b"MZ"), ("x.wav.exe", b"MZ"), ("a%3Fb.wav", b""),
    ("a%3Astream.wav", b""), ("x%20.wav%20", b""), (".%2Fx.wav", b""), ("trailing%20/x.wav", b""), ("big.wav", None),
    ("ding.wav/x.wav", b""), ("con.wav", b""), ("LPT1/x.wav", b""), ("x" * 200 + ".wav", b""), ("a/b/bad.wav", b"junk"),
])
def test_refused_uploads_leave_no_file_behind(monkeypatch, name, content):
    monkeypatch.setattr(library, "MAX_SOUND", 1000)

    async def scenario(client, srv):
        data = content if content is not None else (library.SOUNDS / "ding.wav").read_bytes()
        url = URL(f"http://127.0.0.1:{srv.port}/api/sounds/{name}", encoded=True)
        async with client.session.put(url, data=data) as reply:
            assert reply.status in (400, 404)
            error = (await reply.json())["error"]
            assert error and str(library.SOUNDS) not in error and str(library.SOUNDS).replace("\\", "\\\\") not in error
        assert files(library.SOUNDS) == ["ding.wav"]

    serve(scenario)


def test_a_refused_upload_leaves_no_folder_behind():
    async def scenario(client, _srv):
        await ask(client, "PUT", "/api/sounds/newfolder/bad.wav", b"junk", status=400)
        assert not (library.SOUNDS / "newfolder").exists()

    serve(scenario)


def picture_bytes(kind="PNG", size=(800, 400)):
    out = io.BytesIO()
    Image.new("RGB", size, "red").save(out, kind)
    return out.getvalue()


def test_icons_are_shrunk_saved_as_png_and_not_overwritten():
    async def scenario(client, _srv):
        assert await ask(client, "PUT", "/api/icons/My%20Frog.jpg", picture_bytes("JPEG")) == {"icon": "My Frog"}
        with Image.open(library.ICONS / "My Frog.png") as saved:
            assert saved.size == (384, 192) and saved.format == "PNG"
        assert (await ask(client, "GET", "/api/icons/My%20Frog.png")).startswith(b"\x89PNG")
        for name in ("my%20frog.png", "rain.jpg"):
            await ask(client, "PUT", f"/api/icons/{name}", picture_bytes(), status=409)
        await ask(client, "GET", "/api/icons/nope", status=404)

    serve(scenario)


@pytest.mark.parametrize("name, content", [
    ("bad.png", b"not a picture"), ("empty.png", b""), ("half.png", picture_bytes()[:60]), ("a.b.png", picture_bytes()),
    ("-x.png", picture_bytes()), ("x" * 51 + ".png", picture_bytes()), ("big.png", picture_bytes(size=(900, 900))),
])
def test_refused_icons_leave_nothing_behind(monkeypatch, name, content):
    monkeypatch.setattr(library, "MAX_ICON", 3000)

    async def scenario(client, _srv):
        before = files(library.ICONS)
        assert (await ask(client, "PUT", f"/api/icons/{name}", content, status=400))["error"]
        assert files(library.ICONS) == before

    serve(scenario)


def test_requests_that_are_too_big_or_not_json_objects(monkeypatch):
    monkeypatch.setattr(server, "MAX_JSON", 1000)

    async def scenario(client, _srv):
        reply = await ask(client, "POST", "/api/keys", "x" * 2000, status=413)
        assert reply == {"error": "The request is too big."}
        for body in ("{", "[1]", '"x"'):
            assert "JSON object" in (await ask(client, "POST", "/api/page", body, status=400))["error"]

    serve(scenario)


# ---- layouts -----------------------------------------------------------------------------------------------------------
def test_layouts_are_listed_read_saved_and_deleted():
    async def scenario(client, srv):
        assert await ask(client, "GET", "/api/layouts") == {"layouts": ["test"], "active": "test"}
        got = await ask(client, "GET", "/api/layouts/test")
        assert got["data"] == LAYOUT and got["name"] == "test" and got["rev"] == srv.board.rev
        assert [(p["key"], p["label"]) for p in got["problems"]] == [("3", "Oops")]
        new = await ask(client, "PUT", "/api/layouts/second", {"data": layout.empty(), "rev": None})
        assert new["name"] == "second" and srv.board.layout_name == "test"
        assert await ask(client, "POST", "/api/layouts/second/activate") == {"active": "second"}
        assert srv.board.layout_name == "second" and config.load()["layout"] == "second"
        await ask(client, "DELETE", "/api/layouts/second", status=400)  # it's on the deck
        assert await ask(client, "DELETE", "/api/layouts/test") == {"deleted": "test"}
        await ask(client, "DELETE", "/api/layouts/test", status=400)
        await ask(client, "POST", "/api/layouts/test/activate", status=400)
        assert layout.names() == ["second"]

    serve(scenario)


def test_saving_needs_the_newest_version_and_changes_the_deck_at_once():
    async def scenario(client, srv):
        rev = (await ask(client, "GET", "/api/layouts/test"))["rev"]
        data = pages({"5": key("page", page="next")})
        saved = await ask(client, "PUT", "/api/layouts/test", {"data": data, "rev": rev})
        assert list(srv.board.keys) == [("Main", "5")] and saved["rev"] == srv.board.rev != rev
        reply = await ask(client, "PUT", "/api/layouts/test", {"data": LAYOUT, "rev": rev}, status=409)
        assert "someone else" in reply["error"] and layout.load("test") == data
        await ask(client, "PUT", "/api/layouts/gone", {"data": LAYOUT, "rev": rev}, status=409)
        await ask(client, "PUT", "/api/layouts/test", {"data": LAYOUT})  # no rev: don't check
        for bad in ({}, {"data": None}, {"data": {"pages": []}}):
            await ask(client, "PUT", "/api/layouts/test", bad, status=400)
        assert layout.load("test") == LAYOUT
        await ask(client, "PUT", "/api/layouts/a.b", {"data": LAYOUT}, status=400)

    serve(scenario)


def test_the_active_layout_cannot_be_deleted_under_another_spelling():
    async def scenario(client, _srv):
        async with client.delete("/api/layouts/TEST"):
            pass
        assert (layout.LAYOUTS / "test.json").exists()

    serve(scenario)


def test_set_keys_changes_only_those_keys():
    async def scenario(client, srv):
        reply = await ask(client, "POST", "/api/keys", {"page": "Main", "keys": {"2": None, "4": key("label", "Hi"),
                                                                                "9": None}})
        assert sorted(reply["data"]["pages"][0]["keys"]) == ["1", "3", "4"] and ("Main", "4") in srv.board.keys
        reply = await ask(client, "POST", "/api/keys", {"page": None, "keys": {"2": key("page-name")}})
        assert sorted(reply["data"]["side"]) == ["1", "2"]
        missing = await ask(client, "POST", "/api/keys", {"page": "New", "keys": {}}, status=400)
        assert "New" in missing["error"] and "Main, Two" in missing["error"]
        reply = await ask(client, "POST", "/api/keys", {"page": "New", "create": True, "keys": {"1": key("label")}})
        assert [p["name"] for p in reply["data"]["pages"]] == ["Main", "Two", "New"]
        layout.save("other", layout.empty())
        reply = await ask(client, "POST", "/api/keys", {"layout": "other", "page": "Main", "keys": {"1": key("nope")}})
        assert reply["name"] == "other" and reply["problems"][0]["page"] == "Main"  # saved, and says what's wrong
        assert srv.board.layout_name == "test"

    serve(scenario)


@pytest.mark.parametrize("body", [
    {"page": "Main"}, {"page": "Main", "keys": []}, {"keys": {}}, {"page": "Main", "keys": {"16": key("label")}},
    {"page": "Main", "keys": {"1": "label"}}, {"page": "Main", "keys": {"1": {"action": "label", "files": []}}},
    {"page": None, "keys": {"4": key("label")}}, {"page": "next", "create": True, "keys": {}},
    {"layout": "../x", "page": "Main", "keys": {}},
])
def test_set_keys_refuses_what_would_break_the_file(body):
    async def scenario(client, _srv):
        before = (layout.LAYOUTS / "test.json").read_bytes()
        assert (await ask(client, "POST", "/api/keys", body, status=400))["error"]
        assert (layout.LAYOUTS / "test.json").read_bytes() == before

    serve(scenario)


# ---- doing things ------------------------------------------------------------------------------------------------------
def test_press_reports_what_went_wrong():
    async def scenario(client, srv):
        kitchen = srv.board.player.speakers["Kitchen"]
        assert await ask(client, "POST", "/api/press", {"key": "1"}) == {"ok": True, "running": False}
        assert len(kitchen.voices) == 1
        assert "gone.wav" in (await ask(client, "POST", "/api/press", {"key": 3}, status=400))["error"]
        assert "Nothing happens" in (await ask(client, "POST", "/api/press", {"key": "9"}))["note"]
        assert await ask(client, "POST", "/api/press", {"key": "2", "page": "Main"}) == {"ok": True, "running": False}
        assert srv.board.page == "Two"
        await ask(client, "POST", "/api/press", {"key": "1", "page": "Main"})  # a key on a page that isn't showing
        assert not kitchen.voices  # the loop was stopped
        for body in ({}, {"key": "16"}, {"key": "s1"}, {"key": "1", "page": "Nope"}):
            await ask(client, "POST", "/api/press", body, status=400)

    serve(scenario)


def test_press_down_and_up():
    async def scenario(client, srv):
        kitchen = srv.board.player.speakers["Kitchen"]
        srv.board.keys["Main", "1"].action.settings["mode"] = "hold"
        await ask(client, "POST", "/api/press", {"key": "1", "down": True})
        assert kitchen.voices
        await ask(client, "POST", "/api/press", {"key": "1", "down": False})
        assert not kitchen.voices
        assert "note" in await ask(client, "POST", "/api/press", {"key": "1", "down": False})

    serve(scenario)


def test_run_tries_an_action_and_stop_silences(monkeypatch):
    monkeypatch.setattr(server, "WAIT_S", 0.05)

    async def scenario(client, srv):
        sound = {"action": "sound", "settings": {"files": "ding.wav", "mode": "loop"}}
        assert await ask(client, "POST", "/api/run", sound) == {"ok": True, "running": False}
        assert "no sounds/x.wav" in (await ask(client, "POST", "/api/run",
                                               {"action": "sound", "settings": {"files": "x.wav"}}, status=400))["error"]
        assert "no action" in (await ask(client, "POST", "/api/run", {"action": "nope"}, status=400))["error"]
        (library.SOUNDS / "broken.wav").write_bytes(b"junk")
        assert "broken.wav" in (await ask(client, "POST", "/api/run",
                                          {"action": "sound", "settings": {"files": "broken.wav"}}, status=400))["error"]
        slow = {"action": "macro", "settings": {"steps": [{"action": "wait", "settings": {"seconds": 60}}]}}
        assert await ask(client, "POST", "/api/run", slow) == {"ok": True, "running": True}
        await ask(client, "POST", "/api/run", {"action": "macro", "settings": {"steps": [sound]}})
        playing = (await ask(client, "GET", "/api/state"))["playing"]
        assert len(playing) == 2 and playing[0]["speakers"] == ["Kitchen"] and playing[0]["loop"]
        await ask(client, "POST", "/api/stop", {"id": playing[0]["id"]})
        await ask(client, "POST", "/api/stop", {"id": "999"})
        assert [p["id"] for p in (await ask(client, "GET", "/api/state"))["playing"]] == [playing[1]["id"]]
        await ask(client, "POST", "/api/stop", {})
        assert (await ask(client, "GET", "/api/state"))["playing"] == []

    serve(scenario)


def test_page_state_and_quit():
    async def scenario(client, srv):
        assert await ask(client, "POST", "/api/page", {"page": "next"}) == {"page": "Two"}
        for body in ({"page": "Nope"}, {}):
            await ask(client, "POST", "/api/page", body, status=400)
        state = await ask(client, "GET", "/api/state")
        assert TOKEN not in json.dumps(state)
        assert state["deck"] == {"connected": True, "name": "Test deck", "problem": None, "off": False}
        assert (state["layout"], state["page"], state["pages"]) == ("test", "Two", ["Main", "Two"])
        assert state["layoutRev"] == srv.board.rev and state["layoutProblem"] is None
        assert len(state["keys"]) == 18 and state["problems"][0]["label"] == "Oops"
        assert set(state["speakers"]) == {"Kitchen", "Office", "local"}
        assert await ask(client, "POST", "/api/quit") == {"ok": True}
        assert srv.quitting.is_set()

    serve(scenario)


# ---- settings ----------------------------------------------------------------------------------------------------------
def test_config_is_read_without_the_token_and_changes_apply_at_once():
    async def scenario(client, srv):
        got = await ask(client, "GET", "/api/config")
        assert set(got) == set(server.SETTINGS) and TOKEN not in json.dumps(got)
        got = await ask(client, "PUT", "/api/config", {"brightness": 22, "defaultSpeaker": "local", "localVolume": 7})
        assert got["brightness"] == 22 and srv.board.deck.brightness == 22
        assert srv.board.player.speakers["local"].volume == 7 and srv.board.player.pick("default") == ["local"]
        saved = config.load()
        assert saved["brightness"] == 22 and saved["token"] == TOKEN and saved["port"] == srv.port
        before = config.FILE.read_bytes()
        for bad in ({"token": "x" * 20}, {"port": 9000}, {"layout": "x"}, {"brightness": 200},
                    {"brightness": 50, "defaultSpeaker": "Attic"}, {"speakers": []}):
            assert (await ask(client, "PUT", "/api/config", bad, status=400))["error"]
        assert config.FILE.read_bytes() == before and srv.board.cfg["brightness"] == 22

    serve(scenario)


def test_find_and_test_speakers(monkeypatch):
    async def discover():
        return [("Attic", "HomePod", "addr")]

    monkeypatch.setattr("soundboard.airplay.discover", discover)

    async def scenario(client, _srv):
        assert await ask(client, "POST", "/api/speakers/find") == {"found": [{"name": "Attic", "model": "HomePod"}]}
        assert await ask(client, "POST", "/api/test", {}) == {"dings": {"Kitchen": 1, "Office": 2}}
        assert await ask(client, "POST", "/api/test", {"speaker": "Office"}) == {"dings": {"Office": 2}}
        await ask(client, "POST", "/api/test", {"speaker": "Attic"}, status=400)

    serve(scenario)


# ---- what there is, and pictures ---------------------------------------------------------------------------------------
def test_actions_and_reloading_plugins():
    async def scenario(client, _srv):
        got = await ask(client, "GET", "/api/actions")
        assert {"sound", "page", "hotkey", "clock"} <= {a["id"] for a in got["actions"]} and got["pluginProblems"] == []
        (plugins.PLUGINS / "new").mkdir()
        (plugins.PLUGINS / "new" / "plugin.py").write_text(
            'from soundboard.action import Action\nclass A(Action):\n id, name = "a", "A"\n', encoding="utf-8")
        (plugins.PLUGINS / "broken").mkdir()
        (plugins.PLUGINS / "broken" / "plugin.py").write_text("1/0", encoding="utf-8")
        got = await ask(client, "POST", "/api/plugins/reload")
        assert "new.a" in {a["id"] for a in got["actions"]} and got["pluginProblems"][0]["plugin"] == "broken"

    serve(scenario)


def png_size(data):
    with Image.open(io.BytesIO(data)) as picture:
        assert picture.format == "PNG"
        picture.load()
        return picture.size


def test_pictures_of_the_keys_and_the_deck():
    async def scenario(client, _srv):
        assert png_size(await ask(client, "GET", "/api/picture/deck.png")) == (1320, 688)
        assert png_size(await ask(client, "GET", "/api/picture/1.png")) == (192, 192)
        assert png_size(await ask(client, "GET", "/api/picture/15.png")) == (192, 192)
        for name in ("s1", "s2", "s3"):
            assert png_size(await ask(client, "GET", f"/api/picture/{name}.png")) == (164, 192)
        for name in ("0", "16", "s4"):
            await ask(client, "GET", f"/api/picture/{name}.png", status=404)

    serve(scenario, drawn=True)


def test_a_picture_that_is_not_drawn_yet():
    async def scenario(client, _srv):
        assert "moment" in (await ask(client, "GET", "/api/picture/1.png", status=400))["error"]

    serve(scenario)


@pytest.mark.parametrize("key_data, side", [
    ({"action": "sound", "label": "Rain", "settings": {"files": ["ding.wav"]}}, False),
    ({"action": "sound"}, False), ({"action": "nope", "label": "x"}, False), ({}, False),
    ({"action": "label", "color": "red", "icon": 5, "label": 7}, False), ({"action": "clock"}, True),
    ({"action": "label", "settings": {"text": "Hi"}}, True), ({"action": "macro", "settings": {"steps": "x"}}, False),
    ({"action": "timer"}, False),
])
def test_preview_draws_even_unfinished_keys(key_data, side):
    async def scenario(client, srv):
        data = await ask(client, "POST", "/api/preview", {"key": key_data, "side": side})
        assert png_size(data) == ((164, 192) if side else (192, 192))
        assert not srv.board.player.jobs

    serve(scenario)


def test_preview_marks_a_key_that_will_not_work():
    async def scenario(client, _srv):
        good = await ask(client, "POST", "/api/preview", {"key": key("sound", "A", files="ding.wav")})
        bad = await ask(client, "POST", "/api/preview", {"key": key("sound", "A", files="gone.wav")})
        assert good != bad
        await ask(client, "POST", "/api/preview", {}, status=400)

    serve(scenario)


# ---- starting and stopping ---------------------------------------------------------------------------------------------
def test_run_listens_on_this_pc_only_and_ends_on_quit():
    async def main():
        app = server.Server(make_config(port=free_port(), layout="example"), StubDeck())
        task = asyncio.ensure_future(app.run())
        await asyncio.sleep(0.05)
        app.quitting.set()
        assert await asyncio.wait_for(task, 3) == 0 and app.board.deck.stopped

    asyncio.run(main())


def test_a_port_in_use_is_its_own_exit_code():
    async def main():
        busy = await asyncio.start_server(lambda *_: None, "127.0.0.1", 0)
        port = busy.sockets[0].getsockname()[1]
        app = server.Server(make_config(port=port, layout="example"), StubDeck())
        assert await app.run() == server.EXIT_PORT_IN_USE
        busy.close()
        await app.board.stop()

    asyncio.run(main())


def test_the_supervisor_knows_its_own_server():
    async def scenario(client, srv):
        cfg = {**srv.board.cfg, "token": TOKEN, "port": srv.port}
        assert (await asyncio.to_thread(supervisor.running, cfg))["version"] == __version__
        await asyncio.to_thread(supervisor.refuse_another, cfg)
        other = {**cfg, "token": "x" * 24}
        assert await asyncio.to_thread(supervisor.running, other) is None
        for use in (supervisor.ensure, supervisor.stop):
            with pytest.raises(UserError, match="Another copy of the soundboard is running"):
                await asyncio.to_thread(use, other)
        report = await asyncio.to_thread(supervisor.status_report, {**other, "layout": "test"}, list)
        assert not report["server"]["running"] and "Another copy" in report["problems"][0]["message"]
        assert not srv.quitting.is_set()

    serve(scenario)


def test_a_copy_in_another_folder_with_the_same_config_is_another_one(monkeypatch):
    mine = config.proof(TOKEN, "abc")
    monkeypatch.setattr(config, "ROOT", config.ROOT / "copy")
    assert config.proof(TOKEN, "abc") != mine


def test_without_a_config_the_server_says_so(monkeypatch):
    monkeypatch.setattr(server, "set_up_logging", lambda: None)
    assert server.main() == server.EXIT_CONFIG


# ---- keys on every page, folders and previews ------------------------------------------------------------------------------
def test_set_keys_reaches_every_page_and_makes_folders():
    async def scenario(client, srv):
        reply = await ask(client, "POST", "/api/keys", {"page": "*", "keys": {"15": key("page", page="next"), "9": key("clock")}})
        assert sorted(reply["data"]["everyPage"]) == ["15", "9"] and srv.board.key_at("Two", "15")
        reply = await ask(client, "POST", "/api/keys", {"page": "*", "keys": {"9": None}})
        assert list(reply["data"]["everyPage"]) == ["15"]
        reply = await ask(client, "POST", "/api/keys", {"page": "Box", "create": True, "folder": True, "keys": {"1": key("label")}})
        assert reply["data"]["pages"][-1] == {"name": "Box", "folder": True, "keys": {"1": key("label")}}
        await ask(client, "POST", "/api/keys", {"page": "Main", "keys": {"5": key("folder", page="Box")}})
        state = await ask(client, "GET", "/api/state")
        assert state["pages"] == ["Main", "Two", "Box"] and state["folders"] == ["Box"]
        await ask(client, "POST", "/api/press", {"key": "5"})
        assert srv.board.page == "Box"
        await ask(client, "POST", "/api/press", {"key": "15"})  # the Back key
        assert srv.board.page == "Main"

    serve(scenario)


def test_the_preview_of_a_page_key_depends_on_the_page_it_is_on():
    async def scenario(client, _srv):
        layout_ = {**LAYOUT, "pages": [*LAYOUT["pages"], {"name": "Third"}]}
        await ask(client, "PUT", "/api/layouts/test", {"data": layout_})
        body = {"key": key("page", page="next")}
        first, second = [await ask(client, "POST", "/api/preview", {**body, "page": page}) for page in ("Main", "Two")]
        assert first != second
        assert first == await ask(client, "POST", "/api/preview", {**body, "page": "no such page"})  # the one on the deck

    serve(scenario)


def test_names_of_layouts_ignore_capitals_everywhere():
    async def scenario(client, srv):
        reply = await ask(client, "GET", "/api/layouts/TEST")
        assert reply["name"] == "test"
        await ask(client, "PUT", "/api/layouts/Test", {"data": reply["data"], "rev": reply["rev"]})
        await ask(client, "POST", "/api/layouts/TEST/activate", {})
        assert srv.board.layout_name == "test" and config.load()["layout"] == "test"
        assert "on the deck" in (await ask(client, "DELETE", "/api/layouts/tEST", status=400))["error"]
        assert layout.names() == ["test"]

    serve(scenario)


def test_a_broken_key_works_as_soon_as_its_sound_is_uploaded():
    async def scenario(client, srv):
        assert srv.board.problems()
        await ask(client, "PUT", "/api/sounds/gone.wav", (library.SOUNDS / "ding.wav").read_bytes())
        assert not srv.board.problems()

    serve(scenario)


# Every value of the wrong kind in every place: a readable refusal, never an error of the program itself
ODD = [None, True, 0, -1, 1.5, "", "x", "*", "back", [], ["x"], {}, {"x": 1}, [[]], {"action": ["a"]}, {"action": "sound", "settings": 5},
       {"1": {"action": "macro", "settings": {"steps": [{"action": {}}]}}}, {"1": 5}, "\0", "x" * 300]
FIELDS = {"/api/preview": ("key", "side", "page"), "/api/keys": ("page", "keys", "layout", "create", "folder"),
          "/api/press": ("key", "page", "down"), "/api/run": ("action", "settings"), "/api/page": ("page",), "/api/stop": ("id",),
          "/api/test": ("speaker",), "/api/layouts/new/activate": ("x",)}
GOOD_BODY = {"/api/keys": {"page": "Main", "keys": {"4": key("label")}}, "/api/preview": {"key": key("label")}, "/api/run": {"action": "stop-sounds"},
             "/api/press": {"key": "2"}}


def test_odd_values_are_refused_and_never_crash():
    async def scenario(client, _srv):
        cases = [("POST", path, {**GOOD_BODY.get(path, {}), field: odd}) for path, fields in FIELDS.items() for field in fields for odd in ODD]
        cases += [("PUT", "/api/layouts/new", {"data": odd}) for odd in ODD] + [("PUT", "/api/layouts/new", {"data": LAYOUT, "rev": odd}) for odd in ODD]
        cases += [("PUT", "/api/layouts/new", {"data": {"pages": [{"name": "A", name: odd}], other: odd}})
                  for name in ("name", "keys", "apps", "folder", "x") for other in ("side", "everyPage", "x") for odd in ODD]
        cases += [("PUT", "/api/config", {name: odd}) for name in server.SETTINGS for odd in ODD]
        crashes = []
        for method, path, body in cases:
            async with client.request(method, path, json=body) as reply:
                text = await reply.read()
                if reply.status not in (200, 400, 409) or reply.status != 200 and not json.loads(text)["error"]:
                    crashes.append((method, path, body, text))
        assert not crashes

    serve(scenario)


# ---- packs -----------------------------------------------------------------------------------------------------------
def test_a_pack_goes_out_and_comes_back():
    async def scenario(client, srv):
        async with client.get("/api/packs/TEST") as reply:
            assert reply.status == 200 and reply.content_type == "application/zip"
            data = await reply.read()
        done = await ask(client, "PUT", "/api/packs/Some%20bells", data)
        assert done == {"name": "Some bells", "sounds": ["Some bells/ding.wav"], "icons": [], "layouts": ["test 2"],
                        "unknownSpeakers": [], "leftOut": []}
        assert srv.board.layout_name == "test"  # nothing goes on the deck by itself
        assert "already is a pack" in (await ask(client, "PUT", "/api/packs/some%20bells", data, status=409))["error"]
        assert (await ask(client, "PUT", "/api/packs/Some%20bells?replace=1", data))["layouts"] == ["test 3"]
        for name, body in (("a%2Fb", data), ("..%2Fx", data), ("demo", data), ("new", b"no zip"), ("new", b"")):
            assert (await ask(client, "PUT", f"/api/packs/{name}", body, status=400))["error"]
        await ask(client, "GET", "/api/packs/nothing", status=400)
        assert files(library.SOUNDS) == ["Some bells", "Some bells/ding.wav", "ding.wav"] and not files(server.CACHE)

    serve(scenario)


def test_icons_in_folders():
    async def scenario(client, _srv):
        (library.ICONS / "Pack ü").mkdir()
        Image.new("RGB", (8, 8), "red").save(library.ICONS / "Pack ü" / "door.png")
        assert (await ask(client, "GET", "/api/library"))["icons"] == ["rain", "speaker", "Pack ü/door"]
        for url in ("/api/icons/Pack%20%C3%BC/door", "/api/icons/Pack%20%C3%BC%2Fdoor", "/api/icons/Pack%20%C3%BC%2Fdoor.png"):
            async with client.get(URL(url, encoded=True)) as reply:
                assert reply.status == 200 and (await reply.read())[:4] == b"\x89PNG", url
        await ask(client, "GET", "/api/icons/..%2F..%2Fconfig", status=404)
        layout_ = {"pages": [{"name": "A", "keys": {"1": {"action": "label", "icon": "Pack ü/door"}, "2": {"action": "label", "icon": "../x"}}}]}
        reply = await ask(client, "PUT", "/api/layouts/icons", {"data": layout_})
        assert [p["key"] for p in reply["problems"]] == ["2"]

    serve(scenario)


def test_what_windows_does(monkeypatch):
    done = []
    monkeypatch.setattr(windows, "autostart", lambda: "autostart" in done)
    monkeypatch.setattr(windows, "set_autostart", lambda on: done.append("autostart") if on else done.clear())
    monkeypatch.setattr(windows, "programs", lambda: ["Stream Dock.exe"])

    async def scenario(client, _srv):
        assert await ask(client, "GET", "/api/windows") == {"autostart": False, "startMenu": False, "makersApp": True}
        assert (await ask(client, "PUT", "/api/windows", {"autostart": True}))["autostart"] is True
        for wrong in ({"autostart": "yes"}, {"autostart": False, "shell": True}):
            await ask(client, "PUT", "/api/windows", wrong, status=400)

    serve(scenario)
    assert done == ["autostart"]
