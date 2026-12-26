"""Where Windows starts the soundboard (the Start menu, and when you sign in), and whether the maker's app is running."""
import contextlib
import ctypes
import os
import re
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

from . import CACHE, ROOT, UserError

NAME = "Stream Dock Soundboard"
EXE = ROOT / f"{NAME}.exe"  # only in the portable version, see tools/make_zip.py
PROGRAMS = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
AUTOSTART = PROGRAMS / "Startup" / f"{NAME}.lnk"
MENU_ENTRY = PROGRAMS / f"{NAME}.lnk"
POWERSHELL = Path(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def pythonw():
    """The Python without a window, so nothing shows up on screen."""
    return Path(sys.executable).with_name("pythonw.exe")


def powershell(script, seconds, **values):
    """Run a script without a window and return its exit code. What it works with goes in as environment variables, so
    that nothing in them can become part of the script."""
    return subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-Command", script], timeout=seconds, creationflags=NO_WINDOW,
                          env={**os.environ, **values}, capture_output=True, stdin=subprocess.DEVNULL).returncode


def opens(scheme):
    """Whether a program on this PC opens addresses that start like this ("spotify" for spotify:...)."""
    ask = ctypes.windll.shlwapi.AssocQueryStringW
    for what in (2, 20):  # its .exe, or the id of an app from the Store; "scheme:" alone can also be a leftover
        size = wintypes.DWORD(0)
        if ask(0x1000, what, scheme, "open", None, ctypes.byref(size)) == 1 and size.value > 1:  # 0x1000: it's a kind of address
            return True
    return False


def _write_shortcut(path, target, arguments):
    values = {"HPSB_LNK": str(path), "HPSB_TARGET": str(target), "HPSB_ARGS": arguments, "HPSB_DIR": str(ROOT)}
    # Not with the better known WScript.Shell: it can't handle folders or user names in other alphabets
    script = ("$ErrorActionPreference = 'Stop'; $folder = (New-Object -ComObject Shell.Application).NameSpace((Split-Path $env:HPSB_LNK)); "
              "$s = $folder.ParseName((Split-Path $env:HPSB_LNK -Leaf)).GetLink; $s.Path = $env:HPSB_TARGET; "
              "$s.Arguments = $env:HPSB_ARGS; $s.WorkingDirectory = $env:HPSB_DIR; $s.Save()")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")  # it can only change shortcuts that are there
        if powershell(script, 60, **values):
            raise OSError("the script failed")
    except (OSError, subprocess.SubprocessError):
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        raise UserError("Windows didn't let us make the shortcut.") from None


def _add(path, word):
    if EXE.is_file():
        _write_shortcut(path, EXE, word)
    else:
        _write_shortcut(path, pythonw(), f"-m soundboard {word}")


def belongs(path, folder=None):
    """Whether a shortcut is there and starts the soundboard in this folder: there can be other copies on the PC."""
    try:
        data = path.read_bytes()
    except OSError:
        return False
    # a shortcut holds the folder to start in as UTF-16 text, followed by the length of the text after it
    wanted = re.compile(re.escape(str(folder or ROOT).rstrip("\\")) + r"\\?[\x00-\x1f]", re.IGNORECASE)
    return any(wanted.search(data[at:].decode("utf-16-le", "ignore")) for at in (0, 1))


def autostart():
    return belongs(AUTOSTART)


def set_autostart(on):
    if on:
        _add(AUTOSTART, "run")
    else:
        AUTOSTART.unlink(missing_ok=True)


def in_menu():
    return belongs(MENU_ENTRY)


def set_menu_entry(on):
    if on:
        _add(MENU_ENTRY, "open")
    else:
        MENU_ENTRY.unlink(missing_ok=True)


def forget():
    """Remove our shortcuts, but not those of another copy."""
    for path in (AUTOSTART, MENU_ENTRY):
        if belongs(path):
            path.unlink(missing_ok=True)


def follow_move():
    """If the folder was moved since the last start, let its shortcuts point to the new place."""
    note = CACHE / "place.txt"
    try:
        before = note.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        before = ""
    if before == str(ROOT):
        return
    if before and not os.path.exists(os.path.join(before, "soundboard", "__main__.py")):  # moved, not copied
        for path, word in ((AUTOSTART, "run"), (MENU_ENTRY, "open")):
            if belongs(path, before):
                _add(path, word)
    note.parent.mkdir(exist_ok=True)
    note.write_text(str(ROOT), encoding="utf-8")


class _Process(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("id", wintypes.DWORD), ("heap", ctypes.c_size_t),
                ("module", wintypes.DWORD), ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                ("flags", wintypes.DWORD), ("name", ctypes.c_wchar * 260)]


def programs():
    """The file names of all programs that are running."""
    if os.name != "nt":
        return []
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Process)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return []
    try:
        entry, found = _Process(size=ctypes.sizeof(_Process)), []
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found.append(entry.name)
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        return found
    finally:
        kernel.CloseHandle(snapshot)


def program_of(process):
    """The file name of a program by its process number, like "spotify.exe". "" if Windows won't say."""
    if os.name != "nt":
        return ""
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x1000, False, wintypes.DWORD(process))  # may only ask for its name
    if not handle:
        return ""
    try:
        name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        found = kernel.QueryFullProcessImageNameW(ctypes.c_void_p(handle), 0, name, ctypes.byref(size))
        return os.path.basename(name.value).lower() if found else ""
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def program_name(text):
    """What people write for a program, the way program_of() does: "Spotify" -> "spotify.exe"."""
    name = os.path.basename(text.strip().strip('"')).lower()
    return name if name.endswith(".exe") or not name else f"{name}.exe"


SHELL = ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")  # the desktop and the taskbar


def _owner(window):
    process = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(process))
    return process.value


def windows_of(program):
    """The windows of a program that can be seen. Without a name: the one in front."""
    user, found = ctypes.windll.user32, []
    user.GetForegroundWindow.restype = wintypes.HWND

    def keep(window):
        kind = ctypes.create_unicode_buffer(64)
        user.GetClassNameW(wintypes.HWND(window), kind, 64)
        if kind.value not in SHELL:
            found.append(window)

    if not program.strip():
        if window := user.GetForegroundWindow():
            keep(window)
        return found
    wanted = program_name(program)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(window, _nothing):
        if user.IsWindowVisible(wintypes.HWND(window)) and program_of(_owner(window)) == wanted:
            keep(window)
        return True
    user.EnumWindows(look, 0)
    return found


def close(program):
    """Ask a program's windows to close, like their X does: it can still ask whether to save. Returns how many."""
    found = windows_of(program)
    for window in found:
        ctypes.windll.user32.PostMessageW(wintypes.HWND(window), 0x10, 0, 0)  # WM_CLOSE
    return len(found)


def makers_app_runs():
    """The maker's app would draw on the deck at the same time."""
    return any(re.match(r"(?i)stream.?dock(?! ?soundboard).*\.exe$", name) for name in programs())
