"""The command line, against made-up actions and a made-up server: nothing is pressed, played, searched or installed."""
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import pytest

from soundboard import APP_ID, UserError, __version__, config, layout, library, plugins, supervisor, windows
from soundboard import __main__ as cli
from soundboard.action import Action, Field

TOKEN = "cli-test-token-0123456789"
PNG = b"\x89PNG\r\n\x1a\nnot really a picture"


class Say(Action):
    id, name, description, category = "say", "Say", "Says something.", "Test"
    fields = (Field("text", "text", "Text", required=True), Field("times", "number", "Times", 1, min=1, max=9))


class Page(Action):
    id, name, description, category = "page", "Go to page", "Goes to a page.", "Test"
    fields = (Field("page", "page", "Page"),)


class Folder(Action):
    id, name, description, category = "folder", "Folder", "Opens a folder.", "Test"
    fields = (Field("page", "folder", "Folder", required=True),
              Field("show", "choice", "Shows", options=("icon", "inside")))


class FakeServer:
    """Answers like the real one, from the layout files. `sent` records what was asked of it."""

    def __init__(self):
        self.sent, self.token = [], TOKEN
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                path = unquote(self.path)
                if path.startswith("/api/") and self.headers.get("X-Token") != TOKEN:
                    return self._reply(403, {"error": "Wrong token."})
                fake.sent.append((self.command, path, body))
                try:
                    self._reply(200, fake.answer(self.command, path, body))
                except UserError as e:
                    self._reply(400, {"error": str(e)})

            def _reply(self, status, data):
                content = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            do_GET = do_POST = do_PUT = _handle

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def layout_reply(self, name):
        data = layout.load(name)
        return {"name": name, "rev": "r1", "data": data, "problems": layout.problems(data, plugins.load()[0], [])}

    def answer(self, method, path, body):
        if path.startswith("/status"):
            return {"app": APP_ID, "version": __version__, "proof": config.proof(self.token, path.partition("nonce=")[2])}
        if path == "/api/state":
            return {"deck": {"connected": False, "name": None, "problem": "No deck.", "off": False}, "layout": "example",
                    "page": "Main", "pages": ["Main"], "speakers": {"local": {"state": "idle", "volume": 100}}, "playing": [],
                    "problems": [], "errors": []}
        if path == "/api/actions":
            return {"actions": [k.describe() for k in plugins.load()[0].values()], "pluginProblems": []}
        if path == "/api/library":
            return {"sounds": [{"file": "demo/rain.wav", "name": "Rain"}, {"file": "demo/bell.wav", "name": "Bell"}],
                    "icons": ["rain"], "speakers": [], "defaultSpeaker": "local"}
        if path == "/api/layouts":
            return {"layouts": layout.names(), "active": "example"}
        if path.startswith("/api/picture/"):
            return PNG
        if path.startswith("/api/layouts/"):
            name = path.split("/")[3]
            if method == "PUT":
                layout.save(name, body["data"])
            elif method == "POST":
                return {"active": name}
            return self.layout_reply(name)
        if path == "/api/keys":
            name = body.get("layout", "example")
            data = layout.load(name)
            if body["page"] is None:
                keys = data.setdefault("side", {})
            elif body["page"] == "*":
                keys = data.setdefault("everyPage", {})
            else:
                page = next((p for p in data["pages"] if p["name"] == body["page"]), None)
                if not page:
                    if not body.get("create"):
                        raise UserError(f'There is no page called "{body["page"]}".')
                    data["pages"].append(page := {"name": body["page"], **({"folder": True} if body.get("folder") else {}), "keys": {}})
                keys = page.setdefault("keys", {})
            for position, key in body["keys"].items():
                if key is None:
                    keys.pop(position, None)
                else:
                    keys[position] = key
            layout.save(name, data)
            return self.layout_reply(name)
        if path == "/api/test":
            return {"dings": {"Kitchen": 1}}
        if path == "/api/run" and body["action"] == "nope":
            raise UserError('there is no action "nope".')
        return {"ok": True}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A made-up installation in tmp_path with no server running."""
    for folder in ("layouts", "sounds", "icons"):
        (tmp_path / "home" / folder).mkdir(parents=True)
    root = tmp_path / "home"
    monkeypatch.setattr(layout, "LAYOUTS", root / "layouts")
    monkeypatch.setattr(library, "SOUNDS", root / "sounds")
    monkeypatch.setattr(library, "ICONS", root / "icons")
    monkeypatch.setattr(config, "FILE", root / "config.json")
    monkeypatch.setattr(plugins, "load", lambda: ({"say": Say, "page": Page, "folder": Folder}, []))

    def never(*_args, **_kwargs):
        raise AssertionError("a test reached something real")

    monkeypatch.setattr(supervisor, "start_in_background", lambda cfg: bool(supervisor.running(cfg)))
    monkeypatch.setattr(cli, "find_speakers", never)
    monkeypatch.setattr(supervisor.webbrowser, "open", never)
    config.save({"port": closed_port(), "token": TOKEN, "layout": "example", "speakers": {}})
    layout.save("example", {"pages": [{"name": "Main", "keys": {"1": {"action": "say", "label": "Hi ☕", "settings": {"text": "hi"}}}}]})
    return root


@pytest.fixture
def server(home):
    fake = FakeServer()
    config.save({"port": fake.port, "token": TOKEN, "layout": "example", "speakers": {}})
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def run(capsys):
    """soundboard <arguments> -> (exit code, stdout, stderr)"""
    def run_command(*argv):
        code = cli.main(list(argv))
        out, err = capsys.readouterr()
        return code, out, err
    return run_command


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def data(result):
    return json.loads(result[1])


# ---- the client --------------------------------------------------------------------------------------------------
def test_call(server, home):
    cfg = config.load()
    assert supervisor.running(cfg)["app"] == APP_ID
    assert supervisor.call(cfg, "GET", "/api/picture/deck.png", raw=True) == PNG
    with pytest.raises(UserError, match="no action"):
        supervisor.call(cfg, "POST", "/api/run", {"action": "nope"})
    with pytest.raises(UserError, match="Wrong token"):
        supervisor.call({**cfg, "token": "x" * 20}, "GET", "/api/state")


def test_call_nothing_there(home):
    assert supervisor.call(config.load(), "GET", "/status", timeout=1) is None


# ---- looking and editing, no server needed ------------------------------------------------------------------------
def test_actions(home, run):
    result = run("actions", "say", "--json")
    assert result[0] == 0 and data(result)["actions"][0]["fields"][1]["max"] == 9
    assert "times (number, 1..9" in run("actions")[1]
    assert run("actions", "nope")[0] == 2


def test_errors_are_json(home, run):
    for argv in (("set-key", "Main", "99", "--action", "say"), ("actions", "nope"), ("show", "missing"), ("nonsense",),
                 ("set-key", "Main"), ("new", "../x")):
        code, out, err = run(*argv, "--json")
        assert (code, out) == (2, ""), argv
        assert json.loads(err)["error"], argv


def test_set_change_move_clear(home, run):
    result = run("set-key", "Main", "2", "--action", "say", "--set", "text=Hello there", "times=3", "--label", "Yo", "--json")
    assert result[0] == 0
    assert data(result)["value"] == {"action": "say", "label": "Yo", "settings": {"text": "Hello there", "times": 3}}
    assert run("set-key", "main", "2", "--set", "times=4")[0] == 0  # page names ignore case, settings merge
    assert layout.load("example")["pages"][0]["keys"]["2"]["settings"] == {"text": "Hello there", "times": 4}
    assert run("move-key", "Main", "2", "Main", "1")[0] == 0  # swaps
    assert layout.load("example")["pages"][0]["keys"]["1"]["label"] == "Yo"
    assert run("clear-key", "Main", "1")[0] == 0
    assert list(layout.load("example")["pages"][0]["keys"]) == ["2"]


def test_set_key_json_side_and_new_page(home, run):
    assert run("set-key", "More", "3", '{"action": "say", "settings": {"text": "a"}}')[0] == 2
    assert run("set-key", "More", "3", '{"action": "say", "settings": {"text": "a"}}', "--create")[0] == 0
    assert run("set-key", "-", "s1", '{"action": "say"}', "--json")[0] == 1  # saved, but it has a problem
    assert layout.load("example")["side"]["1"] == {"action": "say"}
    assert run("set-key", "More", "3", "null")[0] == 0
    assert layout.load("example")["pages"][1]["keys"] == {}


def test_check(home, run):
    assert run("check")[0] == 0
    run("set-key", "Main", "5", "--action", "say")
    result = run("check", "--json")
    assert result[0] == 1 and data(result)["problems"][0]["key"] == "5"
    (home / "layouts" / "broken.json").write_text("{", encoding="utf-8")
    assert run("check", "broken")[0] == 1
    assert run("check", "missing")[0] == 2


def test_show_new_layouts(home, run):
    code, out, _err = run("show")
    assert code == 0 and "Hi ☕" in out and out.count("+--------------+") >= 4
    assert data(run("show", "--page", "Main", "--json"))["data"]["pages"][0]["name"] == "Main"
    assert run("new", "Game night", "--from", "example")[0] == 0
    assert run("new", "Game night")[0] == 2
    assert data(run("layouts", "--json")) == {"layouts": ["example", "Game night"], "active": "example"}
    assert run("use", "Game night")[0] == 0 and config.load()["layout"] == "Game night"


def test_sounds_and_icons(home, run):
    assert data(run("sounds", "rain", "--json")) == {"sounds": []}
    assert data(run("icons", "--json")) == {"icons": []}


# ---- setup ---------------------------------------------------------------------------------------------------------
def test_setup_without_speakers_keeps_the_rest(home, run):
    config.save({"port": 9000, "token": TOKEN, "brightness": 33, "speakers": {"Den": {"volume": 7}}, "defaultSpeaker": "Den"})
    assert run("setup", "--speakers", "none", "--json")[0] == 0
    saved = json.loads(config.FILE.read_text(encoding="utf-8"))
    assert (saved["port"], saved["brightness"], saved["token"], saved["speakers"]) == (9000, 33, TOKEN, {})
    assert saved["defaultSpeaker"] == "local"


def test_setup_finds_speakers_without_asking(home, run, monkeypatch):
    config.FILE.unlink()
    monkeypatch.setattr(cli, "find_speakers", lambda: [{"name": n, "model": "m", "address": "a"} for n in ("Kitchen", "Sam’s Room")])
    result = run("setup", "--json")
    assert data(result) == {"speakers": ["Kitchen", "Sam’s Room"], "defaultSpeaker": "Kitchen"}
    assert len(config.load()["token"]) >= 16 and config.load()["token"] not in result[1]
    assert data(run("setup", "--speakers", "sam's room", "--json"))["speakers"] == ["Sam’s Room"]
    assert run("setup", "--speakers", "Attic")[0] == 2
    assert run("setup", "--default", "random")[0] == 0 and config.load()["defaultSpeaker"] == "random"


def test_setup_that_finds_nothing_keeps_the_speakers_and_says_so(home, run, monkeypatch):
    config.save({"port": closed_port(), "token": TOKEN, "speakers": {"Den": {"volume": 7}}, "defaultSpeaker": "Den"})
    monkeypatch.setattr(cli, "find_speakers", list)
    text = run("setup", "--speakers", "all")[1]
    assert "Keeping the ones you had: Den" in text and "on this PC" not in text
    assert config.load()["speakers"]["Den"]["volume"] == 7


def test_setup_brings_the_example_but_never_replaces_a_layout(home, run):
    layout.save("example", layout.empty())
    assert run("setup", "--speakers", "none")[0] == 0 and layout.load("example") == layout.empty()
    (layout.LAYOUTS / "example.json").rename(layout.LAYOUTS / "Mine.json")
    assert run("setup")[0] == 0 and config.load()["layout"] == "Mine"
    (layout.LAYOUTS / "Mine.json").unlink()
    assert run("setup")[0] == 0 and config.load()["layout"] == "example" and len(layout.load("example")["pages"]) > 2


# ---- with the server -----------------------------------------------------------------------------------------------
def test_status(home, run):
    result = run("status", "--json")
    assert result[0] == 1 and data(result)["server"]["running"] is False and TOKEN not in result[1]


def test_status_running(server, run):
    result = run("status", "--json")
    assert data(result)["server"]["running"] and {"message": "Deck: No deck."} in data(result)["problems"]
    assert result[0] == 1 and TOKEN not in result[1]


def test_server_commands(server, run, tmp_path):
    for argv in (("press", "1", "--page", "Main"), ("run", "say", "text=hi", "times=2"), ("page", "next"), ("stop-sounds",),
                 ("test",), ("use", "example")):
        assert run(*argv, "--json")[0] == 0, argv
    posts = [(path, body) for method, path, body in server.sent if method == "POST"]
    assert posts == [("/api/press", {"key": "1", "page": "Main"}),
                     ("/api/run", {"action": "say", "settings": {"text": "hi", "times": 2}}), ("/api/page", {"page": "next"}),
                     ("/api/stop", {}), ("/api/test", {}), ("/api/layouts/example/activate", {})]
    assert run("run", "nope", "--json")[0] == 2
    assert run("picture", str(tmp_path / "deck.png"))[0] == 0 and (tmp_path / "deck.png").read_bytes() == PNG


def test_open_keeps_the_token_off_the_screen(server, run, monkeypatch):
    opened = []
    monkeypatch.setattr(supervisor.webbrowser, "open", lambda url: opened.append(url) or True)
    result = run("open", "--json")
    assert opened == [f"http://127.0.0.1:{server.port}/#{TOKEN}"] and TOKEN not in result[1]
    monkeypatch.setattr(supervisor.webbrowser, "open", lambda url: False)
    assert "browser" in run("open")[2]


def test_the_first_open_needs_no_setup(home, run, monkeypatch):
    config.FILE.unlink()
    opened = []
    monkeypatch.setattr(supervisor, "start_in_background", lambda cfg: True)
    monkeypatch.setattr(supervisor, "refuse_another", lambda cfg: None)
    monkeypatch.setattr(supervisor.webbrowser, "open", lambda url: opened.append(url) or True)
    assert run("open")[0] == 0 and run("open")[0] == 0
    address = f"http://127.0.0.1:8765/#{config.load()['token']}"
    assert opened == [address + ",welcome", address]


def test_opened_twice_in_a_row(home, monkeypatch):
    """The second one finds the port taken, by the first one."""
    monkeypatch.undo()
    cfg = config.check({"port": closed_port(), "token": TOKEN})

    class Second:
        def poll(self):
            return supervisor.EXIT_PORT_IN_USE

    answers = [None, None, None, {"app": APP_ID}, {"app": APP_ID}]
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *_a, **_k: Second())
    monkeypatch.setattr(supervisor, "running", lambda cfg: answers.pop(0) if answers else {"app": APP_ID})
    assert supervisor.start_in_background(cfg) is True
    monkeypatch.setattr(supervisor, "running", lambda cfg: None)
    monkeypatch.setattr(supervisor, "wait_until", lambda check, seconds: check())
    with pytest.raises(UserError, match="Another program"):
        supervisor.start_in_background(cfg)


def test_shortcuts(home, run, monkeypatch):
    made = []

    def write(path, target, arguments):
        made.append((path.name, arguments))
        path.write_bytes((str(windows.ROOT) + "\x03" + arguments).encode("utf-16-le"))

    monkeypatch.setattr(windows, "_write_shortcut", write)
    assert not data(run("status", "--json"))["autostart"]
    assert run("autostart", "on")[0] == 0 and run("shortcut")[0] == 0
    assert made == [("startup.lnk", "-m soundboard run"), ("menu.lnk", "-m soundboard open")]
    assert data(run("status", "--json"))["autostart"]
    assert run("uninstall")[0] == 0
    assert not windows.AUTOSTART.exists() and not windows.MENU_ENTRY.exists()


def test_the_makers_app_is_a_problem(home, run, monkeypatch):
    monkeypatch.setattr(windows, "programs", lambda: ["explorer.exe", "Stream Dock.exe"])
    assert "maker" in run("status")[1]


# ---- every page, and folders --------------------------------------------------------------------------------------
def test_keys_on_every_page(home, run):
    result = run("set-key", "*", "13", "--action", "say", "--set", "text=stop", "--label", "Stop", "--json")
    assert result[0] == 0 and data(result)["page"] == "*"
    assert layout.load("example")["everyPage"]["13"]["label"] == "Stop"
    assert run("move-key", "*", "13", "Main", "2")[0] == 0 and "everyPage" not in layout.load("example")
    assert run("move-key", "Main", "2", "*", "12")[0] == 0
    assert "Every page" not in run("check")[1]
    run("set-key", "*", "9", "--action", "say")
    assert "Every page, key 9" in run("check")[1]
    assert run("clear-key", "*", "9")[0] == 0
    assert "on every page" in run("clear-key", "Main", "12")[1]  # nothing of its own there
    assert "on every page" in run("move-key", "Main", "12", "Main", "3")[2]
    assert list(layout.load("example")["everyPage"]) == ["12"]


def test_folders(home, run):
    result = run("set-key", "Main", "2", "--action", "folder", "--set", "page=Bells", "--create")
    assert result[0] == 0 and 'Made the folder "Bells"' in result[1]
    assert layout.folders(layout.load("example")) == ["Bells"]
    assert run("set-key", "bells", "1", "--action", "say", "--set", "text=ding")[0] == 0
    assert run("set-key", "Main", "3", "--action", "folder", "--set", "page=bells", "--create")[0] == 0  # same folder
    assert layout.load("example")["pages"][0]["keys"]["3"]["settings"]["page"] == "Bells"
    assert len(layout.load("example")["pages"]) == 2
    assert "Back key" in run("clear-key", "Bells", "15")[1]
    assert "Back key" in run("move-key", "Bells", "15", "Bells", "2")[2]
    assert run("move-key", "Bells", "1", "Main", "4")[0] == 0 and run("move-key", "Main", "4", "Bells", "1")[0] == 0
    assert run("set-key", "Main", "5", "--action", "folder", "--set", "page=Nowhere")[0] == 1  # not made without --create


def test_a_full_folder_is_reported(home, run):
    keys = {n: {"action": "say", "settings": {"text": n}} for n in layout.KEYS[:14]}
    layout.save("example", {"pages": [{"name": "Main", "keys": {}}, {"name": "Full", "folder": True, "keys": keys}]})
    result = run("set-key", "Full", "15", "--action", "say", "--set", "text=x")
    assert result[0] == 1 and "no key goes back" in result[1]


def test_show_is_what_the_deck_shows(home, run):
    layout.save("example", {"pages": [{"name": "Main", "keys": {"1": {"action": "folder", "settings": {"page": "Bells"}}}},
                                      {"name": "Two", "keys": {"15": {"action": "say", "label": "Own", "settings": {"text": "a"}}}},
                                      {"name": "Bells", "folder": True, "keys": {}}],
                            "everyPage": {"15": {"action": "page", "settings": {"page": "next"}}}})
    out = run("show", "--page", "Main")[1]
    assert "15 *" in out and "| Bells " in out and "| Two " in out and "Two " not in out.split("\n")[1]
    assert "15 *" not in run("show", "--page", "Two")[1]
    folder = run("show", "--page", "Bells")[1]
    assert "Folder: Bells" in folder and "Back" in folder and "(automatic)" in folder and "15 *" not in folder
    assert "Every page:" in run("show", "--page", "*")[1]
    shown = data(run("show", "--json"))["shown"]
    assert shown["Main"]["15"]["from"] == "*" and shown["Bells"]["15"] == {"from": "Bells", "key": layout.BACK}


def test_page_buttons(home, run):
    run("set-key", "Main", "15", "--action", "say", "--set", "text=a")
    result = run("page-buttons", "--json")
    assert result[0] == 0 and data(result)["ownKeys"] == ["Main key 15"]
    assert [layout.goes_to(layout.load("example")["everyPage"][n]) for n in ("14", "15")] == ["previous", "next"]
    assert run("page-buttons")[0] == 0 and run("page-buttons", "off")[0] == 0
    assert "everyPage" not in layout.load("example")
    run("set-key", "*", "14", "--action", "say", "--set", "text=mine")
    assert run("page-buttons")[0] == 2 and run("page-buttons", "off")[0] == 0
    assert layout.load("example")["everyPage"]["14"]["action"] == "say"


def test_pressing_and_showing_every_page(server, run):
    run("set-key", "*", "13", "--action", "say", "--set", "text=a")
    assert run("press", "13", "--page", "*")[0] == 0
    assert server.sent[-1][2] == {"key": "13", "page": "Main"}
    assert run("press", "2", "--page", "*")[0] == 2
    assert run("page", "*")[0] == 2
