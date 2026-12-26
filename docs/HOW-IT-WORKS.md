# How it works

This document describes the program's architecture, the USB protocol, the security model, testing and the build
process. It is intended for anyone who wants to modify the program.

## Architecture

```
editor.html (browser) ──┐
command line ───────────┼── HTTP on 127.0.0.1 ── server.py ── board.py ──┬── deck.py ── hid.py ── USB deck
MCP server (AI) ────────┘                                                ├── player.py ── airplay.py ── HomePods
                                                                         │           └── local.py ── this PC
                                                                         └── actions/ and plugins/
```

| Module in `soundboard/` | Responsibility |
|---|---|
| `supervisor.py` | Starts the server and restarts it if it stops or hangs; also the HTTP client used by the command line and the MCP server. |
| `tray.py`, `windows.py` | The notification-area icon; the Start menu entry and starting with Windows. |
| `server.py` | The local HTTP API and the editor page. |
| `board.py` | Pages and folders, keys and key presses, following the foreground program, and redrawing what changed. |
| `action.py` | `Action` and `Field`: a single description drives the editor's form, layout validation and the information given to AI tools. |
| `actions/`, `plugins.py` | The built-in actions, and plug-in discovery. A broken plug-in does not affect the others. |
| `layout.py`, `config.py`, `library.py` | Layout files (including how `everyPage` and Back keys apply to a page), `config.json`, and the sound and icon libraries. |
| `pack.py` | [Packs](PACKS.md): a layout with its sounds and icons in one zip, and importing any zip. |
| `images.py`, `rtl.py` | Rendering key images; right-to-left ordering and letter joining for Hebrew and Arabic. |
| `deck.py`, `hid.py` | The USB protocol, using Windows' own HID functions (no driver and no extra package). |
| `player.py`, `mixer.py`, `airplay.py`, `local.py` | Playback state, mixing, and the two kinds of speaker. |
| `winput.py` | Key presses, typing and mouse actions through `SendInput`. |
| `media.py`, `pcsound.py` | Windows media controls (WinRT) and the volume mixer (COM), through ctypes only. |
| `__main__.py`, `mcp.py` | The command line and the MCP server (stdio). |

Everything runs in a single asyncio event loop; only the deck driver, image rendering, audio decoding and the PC's
audio device use threads. The server watches the active layout file, so editing it by hand or with another tool has the
same effect as using the editor.

On first start, the program writes `config.json` with a newly generated secret token. It never writes outside its own
folder, except for the two optional shortcuts (starting with Windows and the Start menu entry).

Three environment variables are available for development and testing:

| Variable | Effect |
|---|---|
| `SOUNDBOARD_NO_DECK=1` | Runs without accessing USB. |
| `SOUNDBOARD_SILENT=1` | Runs without playing sound on the PC. |
| `SOUNDBOARD_NO_TRAY=1` | Runs without the notification-area icon. |

## USB protocol

As implemented in `deck.py` for the 293S V3 (`6603:1014`), HID usage page `0xFFA0`:

- Every command is a report that begins with `CRT\0\0`, padded with zeros to the report size.
- `DIS` wakes the deck, `CLE\0\0\0\xff` clears all images, `STP` displays what was sent, and `LIG\0\0<percent>` sets
  the brightness.
- `CONNECT` is sent after 10 seconds without other traffic. Without a sign of activity, the deck reverts to its own
  start screen.
- An image is sent as `BAT\0\0`, followed by the JPEG's length in two bytes (big-endian) and the slot number, then the
  JPEG split into report-sized chunks. Keys are 96 x 96 pixels and the three areas of the side display are 82 x 96
  pixels, all rotated by 90 degrees.
- The deck numbers slots column by column from the top right; this program numbers keys row by row from the top left.
  `slot = (4 - column) * 3 + row + 1`; the side display uses slots 16 to 18.
- A key press arrives as a report containing `ACK`; the byte 9 positions after it holds the slot, and the byte 10
  positions after it holds whether the key is down.
- If the deck is unplugged while a key is held, it cannot report the release, so the program releases the key itself.
- The device is opened exclusively, so two programs cannot draw over each other.

This protocol was learned from public open-source projects ([THIRD_PARTY.md](../THIRD_PARTY.md)) and verified on a
real 293S V3.

## AirPlay streaming

Starting an AirPlay stream takes several seconds, and a speaker plays only one stream at a time. The program therefore
keeps a single, continuous stream open to each speaker: `mixer.py` sums whatever is currently playing (or silence),
and `airplay.py` passes the result to pyatv as if it were a file. A sound starts as quickly as the buffer allows, any
number of sounds can overlap, and each can loop or fade independently.

- After `idleMinutes` of silence the stream is closed so other devices can use the speaker; the next key press
  reopens it.
- When the PC wakes from sleep the stream is also closed, because pyatv would otherwise send all the audio it missed at
  once. Looping sounds resume after reconnecting; a one-shot sound that was interrupted is not resumed if more than ten
  seconds have passed.

pyatv is designed to stream a single file and stop, so `airplay.py` patches it at run time in four places:

1. It accepts the live mixer as a source.
2. It uses `latencyMs` (the speaker's own value, or the global one) as the buffer instead of 1.5 seconds.
3. It detects when a speaker has stopped responding, so the stream can be reopened.
4. It counts retransmitted packets, an indicator of weak Wi-Fi.

## Security

The server can press keys, type text and run commands, so it is protected as follows:

- It listens only on `127.0.0.1`; nothing else on the network can reach it.
- Every request except the empty editor page and `/status` must carry the secret token from `config.json` in the
  `X-Token` header.
- Before the command line, the MCP server or the executable sends the token, `/status` must prove that the server
  belongs to the same folder and `config.json` (an HMAC of a random challenge, keyed with the token).
- The `Host` header must be `127.0.0.1` or `localhost` with the correct port. This blocks web pages that point their
  own domain name at your PC (DNS rebinding).
- The editor page uses a strict content security policy and cannot be embedded in a frame.
- Sound files are read from and written to `sounds/` only. Paths are validated as text, because merely accessing a
  network path would make Windows attempt to log in to it. Uploads never overwrite existing files.

Out of scope: any program already running under your account can read `config.json`. Plug-ins, `command` keys and
layouts from other people do whatever they are written to do, with your permissions.

## Pinned dependencies

`requirements.txt` pins exact versions so that everyone runs the tested combination, and `constraints.txt` pins their
dependencies. Two pins are especially important:

- **pyatv 0.18.0**: the run-time patches described above depend on its internals. After upgrading, verify all four
  patches and test with a real speaker.
- **srptools 1.0.1**: version 2 breaks pyatv's pairing handshake with HomePods.

## Tests

```
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -B -m pytest tests -q
```

The tests never access a real deck, speaker or keyboard. GitHub Actions runs them on Windows with Python 3.12, 3.13
and 3.14 for every push and pull request.

After changing an action's settings, run `python tools/make_docs.py` (with the `.venv` Python) to regenerate the action
reference in [LAYOUTS.md](LAYOUTS.md); a test checks that it is up to date.

## Building it

```
setup.cmd                                                 once: creates .venv with the packages
.venv\Scripts\python.exe tools\make_zip.py               creates both zips in dist\
```

`setup.cmd` is also how to run the program from source. It requires Python 3.12 to 3.14 (64-bit); to build the zips,
use a Python from python.org. The setup zip contains the source code as it is in this repository. The portable zip
contains:

- `python\`: the Python that ran `make_zip.py`, without the parts that are not needed. Its `python3xx._pth` file makes
  Python ignore everything outside the program's folder, such as `PYTHONPATH` and other Python installations.
- `python\packages\`: exactly the packages in `requirements.txt` and `constraints.txt`, with their licences.
- `Stream Dock Soundboard.exe`: a small launcher (`tools/launcher.cs`) compiled with the C# compiler included in
  Windows. It runs `python\pythonw.exe -m soundboard open` and reports any errors. It is not code-signed.
- The program itself, as it is in this repository, without the tests and tools.

`make_zip.py` stops with an error if a file depends on something a plain Windows installation does not provide, if a
licence text is missing, or if the result does not run. Your own settings, sounds and layouts are never included.

## Releasing a version

1. Update `__version__` in `soundboard/__init__.py` and commit.
2. Push a tag with the same version number, for example `git tag v1.2.0` followed by `git push origin v1.2.0`.

GitHub Actions then runs the tests, builds both zips and publishes the release, using
[RELEASE.md](RELEASE.md) as the release notes.
