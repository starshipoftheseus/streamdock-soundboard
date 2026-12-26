"""Shortcuts, the first start, and the icon next to the clock. Windows itself writes the shortcuts, in tmp_path."""
import ctypes
import os
import subprocess
import sys
import threading
import time

import pytest

from soundboard import UserError, config, supervisor, tray, windows

real_programs, real_write = windows.programs, windows._write_shortcut


@pytest.fixture
def copies(tmp_path, monkeypatch):
    """Two folders with a soundboard. use(folder) makes it the one that is running."""
    def use(name):
        root = tmp_path / name
        (root / "soundboard").mkdir(parents=True, exist_ok=True)
        (root / "soundboard" / "__main__.py").touch()
        monkeypatch.setattr(windows, "ROOT", root)
        monkeypatch.setattr(windows, "EXE", root / "Stream Dock Soundboard.exe")
        monkeypatch.setattr(windows, "CACHE", root / "cache")
        return root
    monkeypatch.setattr(windows, "_write_shortcut", real_write)
    return use


# ---- shortcuts ---------------------------------------------------------------------------------------------------
def test_shortcuts_know_their_folder(copies):
    copies("Zoë's sounds 音")
    assert not windows.autostart() and not windows.in_menu()
    windows.set_autostart(True)
    assert windows.autostart() and not windows.in_menu()
    copies("Zoë's sounds 音 (2)")
    assert not windows.autostart()
    windows.forget()
    assert windows.AUTOSTART.is_file()  # another copy's
    copies("Zoë's sounds")
    assert not windows.autostart()
    copies("Zoë's sounds 音")
    windows.forget()
    assert not windows.AUTOSTART.exists()


def test_the_ready_made_version_starts_with_its_exe(copies, monkeypatch):
    made = []
    monkeypatch.setattr(windows, "_write_shortcut", lambda path, target, arguments: made.append((target, arguments)))
    windows_exe = copies("a") / "Stream Dock Soundboard.exe"
    windows.set_menu_entry(True)
    windows_exe.touch()
    windows.set_menu_entry(True)
    windows.set_autostart(True)
    assert made == [(windows.pythonw(), "-m soundboard open"), (windows_exe, "open"), (windows_exe, "run")]


def test_shortcuts_follow_a_folder_that_moved(copies, tmp_path):
    old = copies("old")
    windows.follow_move()
    windows.set_autostart(True)
    old.rename(tmp_path / "new")
    copies("new")
    windows.follow_move()
    assert windows.autostart() and not windows.belongs(windows.AUTOSTART, old) and not windows.MENU_ENTRY.exists()


def test_a_copy_leaves_the_shortcuts_alone(copies, tmp_path):
    old = copies("old")
    windows.follow_move()
    windows.set_autostart(True)
    new = copies("new")
    (new / "cache").mkdir()
    (new / "cache" / "place.txt").write_text(str(old), encoding="utf-8")
    windows.follow_move()
    assert windows.belongs(windows.AUTOSTART, old) and (new / "cache" / "place.txt").read_text(encoding="utf-8") == str(new)


def test_a_shortcut_that_cannot_be_made(copies, monkeypatch):
    copies("a")
    monkeypatch.setattr(windows.subprocess, "run", lambda *_a, **_k: (_ for _ in ()).throw(OSError("no PowerShell")))
    with pytest.raises(UserError, match="shortcut"):
        windows.set_autostart(True)
    assert not windows.AUTOSTART.exists()


def test_programs(monkeypatch):
    assert any(name.lower().startswith("python") for name in real_programs())
    for name, theirs in {"Stream Dock.exe": True, "StreamDock.exe": True, "Stream Dock AJAZZ Global.exe": True, "stream dock soundboard.exe": False,
                         "StreamDeck.exe": False, "Stream Dock.txt": False}.items():
        monkeypatch.setattr(windows, "programs", lambda name=name: ["System", name])
        assert windows.makers_app_runs() is theirs, name


# ---- the first start ---------------------------------------------------------------------------------------------
def test_first_config():
    assert config.make_first() is True and config.make_first() is False
    assert len(config.load()["token"]) >= 16 and config.load()["defaultSpeaker"] == "local"


@pytest.mark.parametrize("inside, fine", [
    ("Temp1_Stream-Dock-Soundboard-1.1.0.zip\\Stream Dock Soundboard", False),
    ("5f0c_Stream-Dock.zip.b71\\Stream Dock Soundboard", False),
    ("Rar$EXa1234.5678\\Stream Dock Soundboard", False), ("7zO4B1C.tmp", True), ("7zE8A2F01\\Stream Dock Soundboard", False),
    ("pytest\\Stream Dock Soundboard", True)])
def test_not_from_inside_the_zip(inside, fine, monkeypatch, tmp_path):
    monkeypatch.setattr(config.tempfile, "gettempdir", lambda: "C:\\Users\\you\\AppData\\Local\\Temp")
    monkeypatch.setattr(config, "ROOT", f"C:\\Users\\you\\AppData\\Local\\Temp\\{inside}")
    if fine:
        assert config.make_first()
    else:
        with pytest.raises(UserError, match="Extract All"):
            config.make_first()
        assert not config.FILE.exists()
    config.FILE.unlink(missing_ok=True)
    monkeypatch.setattr(config, "ROOT", f"D:\\{inside}")
    assert config.make_first()


def test_a_folder_that_cannot_be_written_to(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FILE", tmp_path / "not there" / "config.json")
    with pytest.raises(UserError, match="Move the whole folder"):
        config.make_first()
    monkeypatch.setattr(config, "FILE", tmp_path / "config.json")
    config.make_first()
    (tmp_path / f"write-test-{os.getpid()}.tmp").mkdir()  # there is one, but nothing can be written any more
    with pytest.raises(UserError, match="Move the whole folder"):
        config.make_first()


# ---- the icon next to the clock ----------------------------------------------------------------------------------
class Client:
    def __init__(self, state=None):
        self.state, self.did = state, []

    def call(self, _cfg, _method, _path, timeout):
        return self.state

    def request(self, _cfg, _method, path, _body):
        self.did.append(path)

    def open_editor(self, _cfg):
        self.did.append("open")

    def quit_here(self, _cfg):
        self.did.append("quit")


@pytest.fixture
def client():
    config.make_first()
    return Client({"deck": {"connected": True}})


def test_menu(client, monkeypatch):
    icon = tray.Tray(client, {})
    texts = {number: (text, flags) for number, text, flags in icon.menu() if number}
    assert icon.menu()[0][1] == "Deck connected" and texts[tray.AUTOSTART][1] == 0
    client.state = {"deck": None}
    assert icon.menu()[0][1] == "No deck connected"
    client.state = None
    assert "answer" in icon.menu()[0][1]
    switched = []
    monkeypatch.setattr(windows, "autostart", lambda: True)
    monkeypatch.setattr(windows, "set_autostart", switched.append)
    assert dict((n, f) for n, _t, f in icon.menu())[tray.AUTOSTART] == tray.MF_CHECKED
    for number in (tray.OPEN, tray.STOP_SOUNDS, tray.AUTOSTART, tray.QUIT):
        icon.do(number)
    assert client.did == ["open", "/api/stop", "quit"] and switched == [False]


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_the_icon_itself(client, monkeypatch):
    """The real window and messages; only the taskbar and what appears on screen are pretend."""
    calls = []

    class Shell:
        @staticmethod
        def Shell_NotifyIconW(what, icon):
            calls.append(what)
            return 1

    said = []
    monkeypatch.setattr(tray, "shell", Shell)
    monkeypatch.setattr(tray, "_say", said.append)
    monkeypatch.delenv("SOUNDBOARD_NO_TRAY")
    icon = tray.Tray(client, {})
    icon.start()
    icon.start()  # a server that was started again: there is an icon already
    assert icon.window and icon.icon.icon and calls == [tray.NIM_ADD, tray.NIM_SETVERSION]

    def until(check):
        deadline = time.monotonic() + 5
        while not check() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert check()

    tray.user.PostMessageW(icon.window, tray.WM_ICON, 0, tray.NIN_SELECT)
    until(lambda: client.did == ["open"])
    monkeypatch.setattr(client, "open_editor", lambda _cfg: (_ for _ in ()).throw(UserError("no browser")))
    tray.user.PostMessageW(icon.window, tray.WM_ICON, 0, tray.NIN_KEYSELECT)
    until(lambda: said == ["no browser"])
    tray.user.PostMessageW(icon.window, icon.taskbar_created, 0, 0)  # the taskbar was started again
    until(lambda: calls.count(tray.NIM_ADD) == 2)
    places = []
    monkeypatch.setattr(icon, "_show_menu", lambda _window, x, y: places.append((x, y)))
    tray.user.PostMessageW(icon.window, tray.WM_ICON, ctypes.c_size_t((1040 << 16) | (-300 & 0xFFFF)).value, tray.WM_CONTEXTMENU)
    until(lambda: places == [(-300, 1040)])  # a screen to the left of the main one
    icon.close()
    assert not icon.thread.is_alive() and calls[-1] == tray.NIM_DELETE and icon.window is None
    icon.close()


@pytest.mark.parametrize("server", ["import time; time.sleep(60)", "import sys; sys.exit(1)"])
def test_quit_works_when_the_server_does_not(server, monkeypatch):
    """One that hangs, and one that keeps crashing; and config.json has been spoilt meanwhile."""
    config.make_first()
    cfg = config.load()
    config.FILE.write_text("{ oops", encoding="utf-8")
    started = []
    real = subprocess.Popen

    def start(_command, **_options):
        started.append(real([sys.executable, "-c", server]))
        return started[-1]

    monkeypatch.setattr(supervisor.subprocess, "Popen", start)
    monkeypatch.setattr(supervisor, "QUIT_S", 0.3)
    monkeypatch.setattr(supervisor, "call", lambda *_a, **_k: None)
    monkeypatch.setattr(supervisor, "quitting", threading.Event())
    icon, codes = tray.Tray(supervisor, cfg), []
    keeper = threading.Thread(target=lambda: codes.append(supervisor._keep_running(cfg, icon)), daemon=True)
    keeper.start()
    time.sleep(1)
    icon.do(tray.QUIT)
    keeper.join(5)
    assert codes == [0] and started and all(child.poll() is not None for child in started)


def test_no_icon_wanted(client):
    icon = tray.Tray(client, {})
    icon.start()
    assert icon.thread.ident is None
    icon.close()
