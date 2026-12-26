"""Keeps the local server running (starts it, checks on it, starts it again if it stops or hangs), and is the
client the command line and the MCP server use to talk to it."""
import contextlib
import hmac
import http.client
import json
import logging
import logging.handlers
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import APP_ID, EXIT_CONFIG, EXIT_PORT_IN_USE, LOGS, ROOT, UserError, config

CHECK_EVERY_S = 5
STARTUP_S = 20
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROGRAMS = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
AUTOSTART = PROGRAMS / "Startup" / "Stream Dock Soundboard.lnk"
MENU_ENTRY = PROGRAMS / "Stream Dock Soundboard.lnk"
log = logging.getLogger("supervisor")
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never send 127.0.0.1 through a proxy


def call(cfg, method, path, body=None, timeout=5, raw=False):
    """Send a request to the running server. Returns its reply (bytes with raw=True), or None if nothing answers.
    An error reply is raised as UserError with the server's text."""
    path = "/" + path.lstrip("/")
    headers = {}
    if path.startswith("/api/"):  # not for /status, which finds out whether it's our server that has the port
        headers["X-Token"] = cfg["token"]
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    request = urllib.request.Request(f"http://127.0.0.1:{cfg['port']}{path}", data, headers, method=method.upper())
    try:
        # Windows takes 2 s to say that nobody is there. If somebody is, connecting takes no time, however busy they are
        socket.create_connection(("127.0.0.1", cfg["port"]), 0.4).close()
        with _opener.open(request, timeout=timeout) as reply:
            content = reply.read()
        return content if raw else json.loads(content)
    except urllib.error.HTTPError as e:
        try:
            message = json.load(e)["error"]
        except (ValueError, KeyError, TypeError, OSError, http.client.HTTPException):
            message = f"The server answered with error {e.code}."
        raise UserError(str(message)) from None
    except (OSError, ValueError, http.client.HTTPException):
        return None


def _status(cfg):
    """(what a soundboard on our port says or None, whether it's the one of this folder and config.json)."""
    nonce = secrets.token_hex(16)
    try:
        status = call(cfg, "GET", f"/status?nonce={nonce}", timeout=3)
    except UserError:
        status = None
    if not isinstance(status, dict) or status.get("app") != APP_ID:
        return None, False
    return status, hmac.compare_digest(str(status.get("proof")).encode(), config.proof(cfg["token"], nonce).encode())


def running(cfg):
    """What our server says about itself, or None if it isn't running."""
    status, ours = _status(cfg)
    return status if ours else None


def refuse_another(cfg):
    """Raise UserError if a soundboard is running that isn't ours: it would neither take our token nor show our keys."""
    status, ours = _status(cfg)
    if status and not ours:
        raise UserError(f"Another copy of the soundboard is running (port {cfg['port']}), from a different folder or with a "
                        'different config.json. Stop that one first: run "soundboard stop" in its folder, or sign out of '
                        "Windows and in again.")


def _python():
    """pythonw.exe has no window, so nothing shows up on screen."""
    return sys.executable.replace("python.exe", "pythonw.exe")


def start_in_background(cfg):
    """Start the supervisor on its own and wait until the server answers. True if it does."""
    if running(cfg):
        return True
    detached = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    started = subprocess.Popen([_python(), "-m", "soundboard", "run"], cwd=ROOT, creationflags=detached, close_fds=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_until(lambda: running(cfg) or started.poll() is not None, STARTUP_S)
    if started.poll() == EXIT_PORT_IN_USE:
        raise UserError(f"Another program is using port {cfg['port']}. Change \"port\" in config.json to another number from 1024 to 65535.")
    return bool(running(cfg))


def ensure(cfg):
    """Start the server if it isn't running, or raise UserError."""
    refuse_another(cfg)
    if not start_in_background(cfg):
        raise UserError("The server didn't start. Look in logs/server.log for the reason.")


def request(cfg, method, path, body=None, timeout=10, raw=False):
    """call() for when an answer is needed."""
    reply = call(cfg, method, path, body, timeout=timeout, raw=raw)
    if reply is None:
        raise UserError("The soundboard server didn't answer. Try: soundboard restart")
    return reply


def stop(cfg):
    """Ask the server to quit; the supervisor then ends too. True if nothing is running afterwards."""
    refuse_another(cfg)
    if not running(cfg):
        return True
    call(cfg, "POST", "/api/quit", {})
    return wait_until(lambda: not running(cfg), 10)


def status_report(cfg, local_problems):
    """Everything about how things are, without the token. local_problems() is used while no server is running."""
    report = {"server": {"running": False, "url": f"http://127.0.0.1:{cfg['port']}/"}, "deck": None,
              "layout": cfg["layout"], "page": None, "pages": [], "speakers": {}, "playing": [], "errors": [],
              "problems": [], "autostart": AUTOSTART.is_file()}
    problems = report["problems"]
    if not running(cfg):
        report["speakers"] = {name: {"volume": sp["volume"]} for name, sp in cfg["speakers"].items()}
        try:
            refuse_another(cfg)
            problems.append({"message": "The server isn't running. Start it with: soundboard start"})
        except UserError as e:
            problems.append({"message": str(e)})
        problems.extend(local_problems())
        return report
    state = request(cfg, "GET", "/api/state")
    report["server"]["running"] = True
    for name in ("deck", "layout", "page", "pages", "speakers", "playing", "errors"):
        report[name] = state.get(name, report[name])
    if (report["deck"] or {}).get("problem"):
        problems.append({"message": f"Deck: {report['deck']['problem']}"})
    if state.get("layoutProblem"):
        problems.append({"message": state["layoutProblem"]})
    for name, speaker in report["speakers"].items():
        if str(speaker.get("state", "")).startswith("error"):
            problems.append({"message": f"Speaker {name}: {speaker['state']}"})
    problems.extend(state.get("problems", []))
    problems.extend({"message": f"Plug-in {p['plugin']}: {p['message']}"}
                    for p in request(cfg, "GET", "/api/actions").get("pluginProblems", []))
    return report


def wait_until(check, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.3)
    return False


def main(cfg):
    LOGS.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOGS / "supervisor.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[handler])
    if running(cfg):
        log.info("already running")
        return 0
    wait = 1
    while True:
        started = time.monotonic()
        child = subprocess.Popen([_python(), "-m", "soundboard", "serve"], cwd=ROOT, creationflags=NO_WINDOW,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        code = _watch(child, cfg)
        if code == 0:
            return 0
        if code in (EXIT_CONFIG, EXIT_PORT_IN_USE):  # trying again won't help; server.log says what's wrong
            log.error("the server can't start, see server.log")
            return code
        wait = 1 if time.monotonic() - started > 60 else min(wait * 2, 60)
        log.warning("the server stopped (code %s), starting it again in %d s", code, wait)
        time.sleep(wait)
        with contextlib.suppress(UserError):  # the server reads it again too, and the port may have changed
            cfg = config.load()


def _watch(child, cfg):
    """Wait for the server to end. If it hangs, end it."""
    started, misses = time.monotonic(), 0
    while True:
        try:
            return child.wait(CHECK_EVERY_S)
        except subprocess.TimeoutExpired:
            pass
        if _status(cfg)[0]:
            misses = 0
        elif time.monotonic() - started > STARTUP_S:
            misses += 1
            if misses >= 3:
                log.warning("the server doesn't answer, ending it")
                child.kill()
                return child.wait()
