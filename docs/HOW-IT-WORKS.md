# How it works

For people who want to change the program.

## The pieces

```
editor.html (browser) ──┐
command line ───────────┼── HTTP on 127.0.0.1 ── server.py ── board.py ──┬── deck.py ── hid.py ── USB deck
MCP server (AI) ────────┘                                                ├── player.py ── airplay.py ── HomePods
                                                                         │           └── local.py ── this PC
                                                                         └── actions/ and plugins/
```

| File in `soundboard/` | Does |
|---|---|
| `supervisor.py` | Starts the server, restarts it if it stops or hangs; also the HTTP client used by the command line and MCP. |
| `tray.py`, `windows.py` | The icon next to the clock; the Start menu entry and starting with Windows. |
| `server.py` | The local HTTP API and the editor page. |
| `board.py` | Pages and folders, keys, presses, following the program in front, redrawing what changed. |
| `action.py` | `Action` and `Field`: one description draws the form, checks files and informs AI tools. |
| `actions/`, `plugins.py` | The built-in actions, and finding plug-ins. A broken plug-in doesn't stop the rest. |
| `layout.py`, `config.py`, `library.py` | Layout files (also what a page shows with `everyPage` and Back), `config.json`, sounds and icons. |
| `pack.py` | [Packs](PACKS.md): a layout with its sounds and icons in one zip, and installing any zip. |
| `images.py`, `rtl.py` | Draws what a key shows; Hebrew and Arabic in the right order and joined. |
| `deck.py`, `hid.py` | The USB protocol, with Windows' own functions (no driver, no extra package). |
| `player.py`, `mixer.py`, `airplay.py`, `local.py` | What is playing, mixing, and the two kinds of speaker. |
| `winput.py` | Key presses, typing and the mouse with `SendInput`. |
| `media.py`, `pcsound.py` | Windows' media controls (WinRT) and volume mixer (COM), with ctypes only. |
| `__main__.py`, `mcp.py` | The command line and the MCP server (stdio). |

Everything runs in one asyncio loop; only the deck driver, drawing, decoding and the PC's sound device use threads.
The server notices when the layout file changes, so editing it by hand or with a tool is as good as using the editor.

The first start writes `config.json` with a new secret token. The program never writes outside its own folder, except for
the two shortcuts you can switch on (start with Windows, Start menu).

`SOUNDBOARD_NO_DECK=1` runs without touching USB, `SOUNDBOARD_SILENT=1` without making a sound on the PC, and
`SOUNDBOARD_NO_TRAY=1` without the icon next to the clock.

## The USB protocol

As `deck.py` speaks it to the 293S V3 (6603:1014), HID usage page `0xFFA0`:

- Every command is a report that starts with `CRT\0\0`, padded with zeros to the report size.
- `DIS` wakes the deck, `CLE\0\0\0\xff` clears all pictures, `STP` shows what was sent, `LIG\0\0<percent>` sets the
  brightness.
- `CONNECT` is sent after 10 quiet seconds. Without a sign of life the deck goes back to its own start picture.
- A picture: `BAT\0\0`, the length of the JPEG in two bytes (big-endian) and the slot, then the JPEG cut into pieces
  of one report each. Keys are 96 x 96 pixels, the three pictures of the side display 82 x 96, all rotated by 90
  degrees.
- The deck counts slots column by column from the top right; this program counts keys row by row from the top left.
  `slot = (4 - column) * 3 + row + 1`; the side display is slots 16 to 18.
- A key press arrives as a report containing `ACK`; 9 bytes after its start is the slot, 10 bytes after whether the
  key is down.
- A deck unplugged with a key held down can't say that it came up, so the program lets go of it itself.
- The device is opened for this program alone, so two programs can't draw over each other.

This was learnt from public open-source projects ([THIRD_PARTY.md](../THIRD_PARTY.md)) and checked on a real 293S V3.

## Why the HomePod stream is one endless mix

Starting an AirPlay stream takes seconds, and a speaker plays one stream at a time. So each speaker gets a single
stream that never ends: `mixer.py` adds together whatever is playing, or silence, and `airplay.py` hands that to
pyatv as if it were a file. A sound starts as fast as the buffer allows, any number can overlap, and each can loop or
fade by itself. After `idleMinutes` of silence the stream is closed so others can use the speaker; the next press
opens it again. When the PC wakes from sleep the stream is ended too, because pyatv would send everything it missed at
once; what was on repeat goes on after connecting again. A sound that plays once and is cut off isn't picked up again
after more than ten seconds.

pyatv was made to stream one file and stop, so `airplay.py` changes it in four places while running:

1. it accepts the live mixer as a source,
2. it uses `latencyMs` (the speaker's own, or else the general one) as the buffer instead of 1.5 seconds,
3. it notices when a speaker has stopped answering, so the stream can be opened again,
4. it counts packets that had to be sent again (a sign of weak Wi-Fi).

## Security

The server can press keys, type and run commands, so:

- it listens on `127.0.0.1` only; nothing else on the network can reach it,
- every request except the empty editor page and `/status` needs the secret token from `config.json` in the
  `X-Token` header,
- before the command line, the MCP server or the exe sends that token, `/status` has to show that it is
  the server of the same folder and `config.json` (an HMAC of a random number with the token),
- the `Host` header must be `127.0.0.1` or `localhost` with the right port, which stops web pages that point their own
  domain name at your PC,
- the editor page has a strict content security policy and can't be framed,
- sound files are only read from and written into `sounds/` (checked on the text of the path, because merely looking
  at a network path would make Windows log in to it), and uploads never overwrite a file.

What this does not protect against: any program already running as you can read `config.json`. And plug-ins, `command`
keys and layouts from other people do whatever they say, with your rights.

## What is pinned, and why

`requirements.txt` fixes exact versions so that everybody runs what was tried. Two matter especially:

- **pyatv 0.18.0**: the changes above rely on its insides. After an upgrade, check all four and try a real speaker.
- **srptools 1.0.1**: version 2 breaks pyatv's handshake with HomePods.

## Tests

```
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -B -m pytest tests -q
```

Tests never touch a real deck, speaker or keyboard. After changing an action's settings run
`python tools/make_docs.py` (with the `.venv` Python) to bring [LAYOUTS.md](LAYOUTS.md) up to date; a test checks it.

## Building it

```
setup.cmd                                                 once: makes .venv, with the packages
.venv\Scripts\python.exe tools\make_zip.py               makes the two zips in dist\
```

`setup.cmd` is also the way to run the program from its source code. It needs Python 3.12 to 3.14 (64-bit); for making the
zips, use one from python.org. The setup zip is the source code as it is here. The portable zip has:

- `python\`: the Python that ran `make_zip.py`, without what isn't needed. The file `python3xx._pth` in it makes Python
  ignore everything outside the program's folder, such as `PYTHONPATH` and other Pythons on the PC.
- `python\packages\`: exactly the packages in `requirements.txt` and `constraints.txt`, with their licences.
- `Stream Dock Soundboard.exe`: a small starter (`tools/launcher.cs`), made with the C# compiler that is part of Windows.
  It runs `python\pythonw.exe -m soundboard open` and shows what goes wrong. It isn't signed.
- the program itself, as it is here, without the tests and tools.

`make_zip.py` stops if a file needs something that a PC with only Windows doesn't have, if a licence text is missing, or
if the result doesn't run. Your own settings, sounds and layouts never go into the zip.

To publish a version: change `__version__` in `soundboard/__init__.py`, commit, and upload a tag with the same number
(`git tag v1.2.0`, then `git push origin v1.2.0`). GitHub then runs the tests, builds both zips and makes the release.
