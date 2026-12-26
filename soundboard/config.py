"""Load, check and save config.json."""
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile

from . import ROOT, UserError

FILE = ROOT / "config.json"
ARROWS = ("up", "down", "left", "right")
LATENCY_MS = (250, 2000)  # the range HomePods accept
DEFAULTS = {"port": 8765, "layout": "example", "brightness": 60, "deckOffMinutes": 0, "latencyMs": 500, "idleMinutes": 15,
            "defaultSpeaker": "local", "localVolume": 100, "speakers": {}}


def _number(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise UserError(f"config.json: {what} must be a number from {low} to {high}, not {value!r}.")
    return value


def check(raw):
    """Return a complete, valid config, or raise UserError saying what to fix."""
    if not isinstance(raw, dict):
        raise UserError("config.json must be a JSON object, like config.example.json.")
    cfg = {**DEFAULTS, **raw}
    cfg["port"] = int(_number(cfg["port"], 1024, 65535, '"port"'))
    cfg["latencyMs"] = int(_number(cfg["latencyMs"], *LATENCY_MS, '"latencyMs"'))
    cfg["idleMinutes"] = _number(cfg["idleMinutes"], 0, 1440, '"idleMinutes"')
    cfg["brightness"] = int(_number(cfg["brightness"], 1, 100, '"brightness"'))
    cfg["deckOffMinutes"] = _number(cfg["deckOffMinutes"], 0, 1440, '"deckOffMinutes"')
    cfg["localVolume"] = int(_number(cfg["localVolume"], 0, 100, '"localVolume"'))
    if not isinstance(cfg["layout"], str):
        raise UserError('config.json: "layout" must be the name of a file in layouts/, without .json.')
    if not isinstance(cfg.get("token"), str) or len(cfg["token"]) < 16:
        raise UserError('config.json has no "token". Run: soundboard setup')
    if not isinstance(cfg["speakers"], dict):
        raise UserError('config.json: "speakers" must be an object, like {"Kitchen": {"volume": 40}}.')
    speakers = {}
    for name, sp in cfg["speakers"].items():
        if name in ("local", "random", "all", "default", ""):
            raise UserError(f'config.json: a speaker can\'t be called "{name}"; rename it in the Home app.')
        if not isinstance(sp, dict):
            raise UserError(f'config.json: speaker "{name}" must be an object, like {{"volume": 40}}.')
        mark = str(sp.get("mark") or name[:1].upper())
        speakers[name] = {
            "volume": _number(sp.get("volume", 40), 0, 100, f'the volume of "{name}"'),
            "mark": mark if mark in ARROWS else mark[:2],
        }
        if sp.get("latencyMs") is not None:  # without its own, a speaker follows the general one
            speakers[name]["latencyMs"] = int(_number(sp["latencyMs"], *LATENCY_MS, f'the latencyMs of "{name}"'))
    cfg["speakers"] = speakers
    if cfg["defaultSpeaker"] not in ("local", "random", *speakers):
        raise UserError(f'config.json: "defaultSpeaker" is "{cfg["defaultSpeaker"]}", which isn\'t one of your speakers '
                        f'({", ".join(speakers) or "none set up"}), "random" or "local".')
    if cfg["defaultSpeaker"] == "random" and not speakers:
        raise UserError('config.json: "defaultSpeaker" is "random", but there are no speakers.')
    return cfg


def load():
    try:
        raw = json.loads(FILE.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise UserError("There is no config.json yet. Open the soundboard once first, or run: soundboard setup") from None
    except json.JSONDecodeError as e:
        raise UserError(f"config.json isn't valid JSON (line {e.lineno}: {e.msg}).") from None
    except UnicodeDecodeError:
        raise UserError("config.json must be saved as UTF-8.") from None
    return check(raw)


def save(cfg):
    tmp = FILE.with_suffix(".tmp")  # so a crash half-way can't leave a broken file
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(FILE)


def make_first():
    """Write a config.json to begin with, if there is none. True if it did. Raises UserError if this folder is no place
    for the soundboard."""
    probe = FILE.with_name(f"write-test-{os.getpid()}.tmp")
    try:
        probe.write_bytes(b"")
        probe.unlink(missing_ok=True)
    except OSError:
        raise UserError(f"The soundboard keeps its settings in its own folder, but can't write to it:\n{ROOT}\n"
                        "Move the whole folder somewhere else, for example to Documents, and start it there.") from None
    if FILE.exists():
        return False
    # programs that open zips put a file you double-click there in a folder that is thrown away afterwards
    inside = str(ROOT).casefold().removeprefix(tempfile.gettempdir().casefold())
    if inside != str(ROOT).casefold() and re.search(r"[\\/]([^\\/]*\.zip(\.[^\\/]*)?|rar\$[^\\/]*|7z[^\\/.]*)([\\/]|$)", inside):
        raise UserError('This is still inside the zip. Right-click the zip, choose "Extract All", and start the soundboard in the folder you get.')
    save(check({"token": new_token()}))
    return True


def new_token():
    return secrets.token_urlsafe(24)


def proof(token, nonce):
    """How the server shows that it belongs to this folder and config.json, without giving away the token."""
    return hmac.new(token.encode(), f"{nonce}\n{str(ROOT).casefold()}".encode(), hashlib.sha256).hexdigest()
