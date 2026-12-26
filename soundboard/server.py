"""The local web server: the editor page, the command line and AI tools all control the deck through it.

It can press keys, type and run commands, so it's careful about who may ask. It only listens on this PC (127.0.0.1),
and since any website open in a browser here can send requests to that address too, every request must be addressed
to this server by name (Host check) and bring the secret token from config.json in a header."""
import asyncio
import contextlib
import hmac
import io
import json
import logging
import logging.handlers
import re
import secrets
import sys

from aiohttp import web

from . import APP_ID, CACHE, EXIT_CONFIG, EXIT_PORT_IN_USE, ICONS, LOGS, ROOT, SOUNDS, UserError, __version__, config, images, layout, library, mcp, pack, windows
from .board import Board, face, file_revision
from .deck import POSITIONS
from .player import Player

EDITOR = ROOT / "soundboard" / "editor.html"
MAX_JSON = 5 * 1024 * 1024
WAIT_S = 10   # how long "run" and "press" wait to tell whether it worked
SETTINGS = ("speakers", "defaultSpeaker", "localVolume", "brightness", "deckOffMinutes", "idleMinutes", "latencyMs")
log = logging.getLogger("server")


class Conflict(UserError):
    """What the request is based on is out of date."""


def set_up_logging():
    LOGS.mkdir(exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(LOGS / "server.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if sys.stderr:  # None under pythonw
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    for noisy in ("pyatv", "aiohttp.access"):
        logging.getLogger(noisy).setLevel(logging.ERROR)


def png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return web.Response(body=out.getvalue(), content_type="image/png")


class Server:
    def __init__(self, cfg, deck=None):
        self.token, self.port = cfg["token"], cfg["port"]
        self.hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.quitting = asyncio.Event()
        self.board = Board(cfg, Player(cfg), deck)
        self.app = web.Application(middlewares=[self.guard], client_max_size=MAX_JSON)
        self.app.add_routes([
            web.get("/", self.editor), web.get("/status", self.status), web.get("/api/state", self.state),
            web.get("/api/picture/{name}.png", self.picture), web.post("/api/preview", self.preview),
            web.get("/api/actions", self.actions), web.post("/api/plugins/reload", self.reload_plugins),
            web.get("/api/library", self.library),
            web.get("/api/icons/{name:.+}", self.icon), web.put("/api/icons/{name}", self.put_icon),
            web.get("/api/sounds/{file:.+}", self.sound), web.put("/api/sounds/{file:.+}", self.put_sound),
            web.get("/api/packs/{name}", self.get_pack), web.put("/api/packs/{name}", self.put_pack),
            web.get("/api/layouts", self.layouts), web.get("/api/layouts/{name}", self.get_layout),
            web.put("/api/layouts/{name}", self.put_layout), web.delete("/api/layouts/{name}", self.delete_layout),
            web.post("/api/layouts/{name}/activate", self.activate), web.post("/api/keys", self.set_keys),
            web.post("/api/press", self.press), web.post("/api/run", self.run_action), web.post("/api/page", self.page),
            web.post("/api/stop", self.stop), web.get("/api/config", self.get_config), web.put("/api/config", self.put_config),
            web.post("/api/speakers/find", self.find_speakers), web.post("/api/test", self.test), web.post("/api/quit", self.quit),
            web.get("/api/windows", self.get_windows), web.put("/api/windows", self.put_windows),
            web.get("/api/assistant", self.assistant),
        ])

    @web.middleware
    async def guard(self, request, handler):
        try:
            if request.headers.get("Host", "").lower() not in self.hosts:
                response = self.refuse("Wrong address.", 403)
            elif request.path not in ("/", "/status") and not hmac.compare_digest(request.headers.get("X-Token", "").encode(), self.token.encode()):
                response = self.refuse("Wrong or missing token. Open the editor by starting Stream Dock Soundboard again, or run: soundboard open", 403)
            else:
                response = await handler(request)
        except web.HTTPException as e:
            response = self.refuse("The request is too big." if e.status == 413 else e.reason, e.status)
        except Conflict as e:
            response = self.refuse(str(e), 409)
        except UserError as e:
            response = self.refuse(str(e), 400)
        except Exception as e:
            log.exception("%s %s failed", request.method, request.path)
            response = self.refuse(f"{type(e).__name__}: {e}", 500)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"  # other sites may not embed any of this
        return response

    @staticmethod
    def refuse(text, status):
        return web.json_response({"error": text}, status=status)

    @staticmethod
    async def body(request):
        try:
            data = json.loads(await request.text() or "{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise UserError("The request must be a JSON object.")
        return data

    # -- the page and its pictures
    async def editor(self, _request):
        # Even if a name with HTML in it slipped through somewhere, the page can't load or send anything elsewhere
        policy = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' blob: data:; "
                  "media-src blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        return web.Response(text=EDITOR.read_text(encoding="utf-8"), content_type="text/html",
                            headers={"Content-Security-Policy": policy, "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})

    async def status(self, request):
        """Needs no token, so that the program asking can first find out whom it would give the token to."""
        return web.json_response({"app": APP_ID, "version": __version__, "proof": config.proof(self.token, request.query.get("nonce", ""))})

    async def state(self, _request):
        board, deck, player = self.board, self.board.deck, self.board.player
        keys = {p: {"rev": board.revs[p], "on": bool(board._looks.get(p, {}).get("on"))} for p in POSITIONS}
        return web.json_response({
            "deck": {"connected": deck.connected, "name": deck.name, "problem": deck.problem, "off": deck.off},
            "layout": board.layout_name, "layoutRev": board.rev, "layoutProblem": board.layout_problem,
            "page": board.page, "pages": board.page_names(), "folders": layout.folders(board.data), "keys": keys, "problems": board.problems(),
            "playing": [{"id": j.id, "label": j.label, "speakers": j.speakers, "seconds": j.seconds, "loop": j.loop} for j in player.playing()],
            "speakers": player.status(), "errors": list(board.errors)})

    async def picture(self, request):
        name, pictures = request.match_info["name"], self.board.pictures
        if name == "deck":
            return await asyncio.to_thread(lambda: png(images.whole_deck(dict(pictures))))
        if name not in POSITIONS:
            raise web.HTTPNotFound()
        if name not in pictures:
            raise UserError("Not drawn yet. Try again in a moment.")
        return await asyncio.to_thread(png, pictures[name])

    async def preview(self, request):
        body = await self.body(request)
        key, side, board = body.get("key"), bool(body.get("side")), self.board
        if not isinstance(key, dict):
            raise UserError('"key" is missing.')
        kind = board.actions.get(str(key.get("action")))
        page = body["page"] if body.get("page") in board.page_names() else board.page
        look = face(key, kind)
        try:
            _kind, settings = layout.check_key(key, self.context(), side)
            action = kind(settings, board, "preview", _Preview(look))  # some keys show more than icon and label
            action.close()
            look = {**face(key, kind, action, page), **action.key.look}
        except Exception as e:  # also a plug-in's mistakes
            look["bad"] = True
            if not isinstance(e, UserError):
                log.info("preview: %s: %s", type(e).__name__, e)
        for name in ("color", "labelColor"):
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(look.get(name))):
                look[name] = None
        return await asyncio.to_thread(lambda: png(images.draw(look, side)))

    def context(self):
        return layout.context_for(self.board.data, self.board.actions, self.board.speaker_names())

    # -- what there is to choose from
    async def actions(self, _request):
        return web.json_response({"actions": [a.describe() for a in self.board.actions.values()], "pluginProblems": self.board.plugin_problems})

    async def reload_plugins(self, request):
        self.board.reload_plugins()
        return await self.actions(request)

    async def library(self, _request):
        sounds = await asyncio.to_thread(library.scan)
        return web.json_response({"sounds": sounds, "icons": library.icon_names(), "speakers": self.board.speaker_names(),
                                  "defaultSpeaker": self.board.cfg["defaultSpeaker"]})

    async def icon(self, request):
        name = request.match_info["name"]
        path = library.icon_path(name) or library.icon_path(re.sub(r"\.(png|jpg|gif)$", "", name))
        if not path:
            raise web.HTTPNotFound()
        return web.FileResponse(path)

    async def put_icon(self, request):
        name = re.sub(r"\.(png|jpe?g|webp|gif|bmp)$", "", request.match_info["name"], flags=re.I)
        if not re.fullmatch(r"\w[\w -]{0,49}", name) or library.BAD_NAME.search(name):
            raise UserError("An icon's name may only have letters, digits, spaces, - and _.")
        if library.icon_path(name):
            raise Conflict(f'There already is an icon called "{name}".')
        data = await self.read(request, library.MAX_ICON)
        ICONS.mkdir(exist_ok=True)
        await asyncio.to_thread(library.save_picture, data, ICONS / f"{name}.png")  # or .gif, if it moves
        self.board.retry()
        return web.json_response({"icon": name})

    async def sound(self, request):
        path = library.full_path(request.match_info["file"])
        if path.suffix.lower() not in library.EXTENSIONS or not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path)

    async def put_sound(self, request):
        file = request.match_info["file"]
        path = library.full_path(file)
        if path.suffix.lower() not in library.EXTENSIONS:
            raise UserError(f"{path.name}: only {', '.join(library.EXTENSIONS)} files can be used.")
        if len(file) > 150 or any(library.BAD_NAME.search(part) or part != part.strip(" .") for part in file.split("/")):
            raise UserError(f"{path.name[:60]} can't be a file name.")
        if path.exists():
            raise Conflict(f"There already is a sound called {path.name}.")
        new = path.with_name(path.name + ".tmp")
        made = [folder for folder in path.parents if not folder.exists()]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            size = 0
            with open(new, "wb") as out:
                async for chunk in request.content.iter_chunked(256 * 1024):
                    size += len(chunk)
                    if size > library.MAX_SOUND:
                        raise UserError(f"{path.name} is too big.")
                    out.write(chunk)
            new.rename(path)
            await asyncio.to_thread(library.seconds, path)  # is it really audio?
        except UserError:
            path.unlink(missing_ok=True)
            raise
        except OSError as e:
            log.warning("saving %s: %s", file, e)
            raise UserError(f"{path.name} can't be saved there ({e.strerror}).") from None
        finally:
            with contextlib.suppress(OSError):  # nothing half-finished stays behind
                new.unlink(missing_ok=True)
                for folder in made if not path.exists() else ():
                    folder.rmdir()
        self.board.retry()
        return web.json_response({"file": path.relative_to(SOUNDS).as_posix()})

    @staticmethod
    async def read(request, limit):
        data = b""
        async for chunk in request.content.iter_chunked(256 * 1024):
            data += chunk
            if len(data) > limit:
                raise UserError("That file is too big.")
        return data

    # -- packs
    @contextlib.contextmanager
    def pack_file(self):
        """A place for a zip while it's on its way."""
        CACHE.mkdir(exist_ok=True)
        file = CACHE / f"{secrets.token_hex(8)}.zip"
        try:
            yield file
        finally:
            with contextlib.suppress(OSError):
                file.unlink(missing_ok=True)

    async def get_pack(self, request):
        """A layout with its sounds and icons, as a zip."""
        with self.pack_file() as file:
            await asyncio.to_thread(pack.export, request.match_info["name"], file)
            response = web.StreamResponse(headers={"Content-Type": "application/zip", "Content-Length": str(file.stat().st_size)})
            await response.prepare(request)
            with open(file, "rb") as source:
                while chunk := await asyncio.to_thread(source.read, 1024 * 1024):
                    await response.write(chunk)
            return response

    async def put_pack(self, request):
        """Install a pack under this name. Nothing in it goes on the deck by itself."""
        name = pack.check_name(request.match_info["name"])
        with self.pack_file() as file:
            size = 0
            with open(file, "wb") as out:
                async for chunk in request.content.iter_chunked(1024 * 1024):
                    size += len(chunk)
                    if size > pack.MAX_BYTES:
                        raise UserError("This pack is too big.")
                    out.write(chunk)
            try:
                done = await asyncio.to_thread(pack.install, file, name, "replace" in request.query, self.board.speaker_names())
            except pack.Exists as e:
                raise Conflict(str(e)) from None
        self.board.retry()
        return web.json_response(done)

    # -- layouts
    async def layouts(self, _request):
        return web.json_response({"layouts": layout.names(), "active": self.board.layout_name})

    def layout_reply(self, name):
        data, rev = layout.load(name), file_revision(name)
        return web.json_response({"name": name, "rev": rev, "data": data,
                                  "problems": layout.problems(data, self.board.actions, self.board.speaker_names())})

    async def get_layout(self, request):
        return self.layout_reply(layout.spelled(request.match_info["name"]))

    def save_layout(self, name, data, rev=None):
        if rev is not None and rev != file_revision(name):
            raise Conflict("The layout was changed by someone else in the meantime.")
        layout.save(name, data)
        if name == self.board.layout_name:
            self.board.load_layout(name)

    async def put_layout(self, request):
        name, body = layout.spelled(request.match_info["name"]), await self.body(request)
        self.save_layout(name, body.get("data"), body.get("rev"))
        return self.layout_reply(name)

    async def delete_layout(self, request):
        name = layout.spelled(request.match_info["name"])
        if name == self.board.layout_name:
            raise UserError("This layout is on the deck now. Choose another one first.")
        path = layout.path_for(name)
        if not path.is_file():
            raise UserError(f'There is no layout called "{name}".')
        path.unlink()
        return web.json_response({"deleted": name})

    async def activate(self, request):
        name = layout.spelled(request.match_info["name"])
        self.board.use_layout(name)
        return web.json_response({"active": name})

    async def set_keys(self, request):
        body = await self.body(request)
        name, page_name, keys = layout.spelled(body.get("layout") or self.board.layout_name), body.get("page"), body.get("keys")
        if not isinstance(keys, dict):
            raise UserError('"keys" must be an object like {"3": {...}, "4": null}.')
        if "page" not in body:
            raise UserError('"page" is missing (null means the side display, "*" every page).')
        data = layout.load(name)
        if page_name is None:
            place = data.setdefault("side", {})
        elif page_name == layout.EVERY:
            place = data.setdefault("everyPage", {})
        else:
            page = next((p for p in data["pages"] if p["name"] == page_name), None)
            if not page and body.get("create"):
                page = {"name": page_name, **({"folder": True} if body.get("folder") else {}), "keys": {}}
                data["pages"].append(page)
            if not page:
                raise UserError(f'There is no page called "{page_name}". There are: {", ".join(p["name"] for p in data["pages"])}.')
            place = page.setdefault("keys", {})
        for position, key in keys.items():
            if key is None:
                place.pop(position, None)
            else:
                place[position] = key
        self.save_layout(name, data)
        return self.layout_reply(name)

    # -- doing things
    async def press(self, request):
        body = await self.body(request)
        position, page, down = str(body.get("key")), body.get("page"), body.get("down")
        if position not in layout.KEYS:
            raise UserError(f'There is no key "{position}". Use "1" to "15".')
        if page is not None and page not in self.board.page_names():
            raise UserError(f'There is no page called "{page}".')
        if down is not None:
            return await self.outcome(self.board.press(position, bool(down), page))
        task = self.board.press(position, True, page)
        await asyncio.sleep(0.05)
        self.board.press(position, False)
        return await self.outcome(task)

    async def outcome(self, task):
        """Wait a little, so that whoever asked hears about it if it goes wrong."""
        if task is None:
            return web.json_response({"ok": True, "note": "Nothing happens on that key."})
        done, _ = await asyncio.wait([task], timeout=WAIT_S)
        if done and not task.cancelled() and task.result():
            raise UserError(task.result())
        return web.json_response({"ok": True, "running": not done})

    async def run_action(self, request):
        body = await self.body(request)
        action = self.board.make([{"action": body.get("action"), "settings": body.get("settings") or {}}], "run")[0]
        return await self.outcome(self.board.spawn(self.board.do(action, action.press)))

    async def page(self, request):
        self.board.go_to((await self.body(request)).get("page"))
        return web.json_response({"page": self.board.page})

    async def stop(self, request):
        body, player = await self.body(request), self.board.player
        if "id" in body:
            if job := player.jobs.get(str(body["id"])):
                player.stop(job, 300)
        else:
            self.board.stop_sounds()
        return web.json_response({"ok": True})

    # -- settings
    async def get_config(self, _request):
        return web.json_response({name: self.board.cfg[name] for name in SETTINGS})

    async def put_config(self, request):
        body = await self.body(request)
        if unknown := [name for name in body if name not in SETTINGS]:
            raise UserError(f'"{unknown[0]}" can\'t be changed here. These can: {", ".join(SETTINGS)}.')
        self.board.save_config(**body)
        return await self.get_config(request)

    async def find_speakers(self, _request):
        from .airplay import discover
        return web.json_response({"found": [{"name": name, "model": model} for name, model, _address in await discover()]})

    async def test(self, request):
        return web.json_response({"dings": await self.board.player.test((await self.body(request)).get("speaker"))})

    async def get_windows(self, _request):
        return web.json_response({"autostart": windows.autostart(), "startMenu": windows.in_menu(),
                                  "makersApp": await asyncio.to_thread(windows.makers_app_runs)})

    async def put_windows(self, request):
        """Start with Windows, or not; be in the Start menu, or not."""
        change = {"autostart": windows.set_autostart, "startMenu": windows.set_menu_entry}
        body = await self.body(request)
        for name, on in body.items():
            if name not in change or not isinstance(on, bool):
                raise UserError('Send {"autostart": true or false, "startMenu": true or false}.')
        for name, on in body.items():
            await asyncio.to_thread(change[name], on)
        return await self.get_windows(request)

    async def assistant(self, _request):
        return web.json_response({"message": mcp.setup()})

    async def quit(self, _request):
        self.quitting.set()
        return web.json_response({"ok": True})

    async def run(self):
        runner = web.AppRunner(self.app)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", self.port).start()
        except OSError:
            log.error('Port %d is already used by another program. Pick another "port" in config.json and start again', self.port)
            return EXIT_PORT_IN_USE
        log.info("ready on http://127.0.0.1:%d", self.port)
        await self.board.start()
        await self.quitting.wait()
        await self.board.stop()
        # Python logs an AssertionError when somebody connects at the very moment of closing, as "soundboard stop" may
        asyncio.get_running_loop().set_exception_handler(lambda _loop, context: log.debug("while closing: %s", context["message"]))
        await runner.cleanup()
        log.info("stopped")
        return 0


class _Preview:
    """Stands in for a key while its picture is being previewed."""

    def __init__(self, base):
        self.look, self.base = {}, base

    def show(self, **look):
        self.look.update(look)


def main():
    """Run until told to quit. Returns an exit code."""
    set_up_logging()
    try:
        cfg = config.load()
        layout.add_example()
    except UserError as e:
        log.error("%s", e)
        return EXIT_CONFIG

    async def serve():
        return await Server(cfg).run()

    return asyncio.run(serve())
