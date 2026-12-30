# Stream Dock Soundboard

[![Tests](https://github.com/starshipoftheseus/streamdock-soundboard/actions/workflows/test.yml/badge.svg)](https://github.com/starshipoftheseus/streamdock-soundboard/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Stream Dock Soundboard is a Windows application that runs the **Mirabox Stream Dock 293S V3** without the
manufacturer's software. It plays sounds on HomePods and other AirPlay speakers (or on the PC itself), sends keyboard
shortcuts, runs macros and organises keys into pages and folders, all configured from an editor in your browser.

> **Disclaimer:** This project is independent. It is not made by, endorsed by or affiliated with MiraBox or Apple.

![The browser-based editor: the deck's keys in the centre, actions and sounds on the left, key settings on the right](docs/editor.png)

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Getting started](#getting-started)
- [Built-in actions](#built-in-actions)
- [Sounds, icons and packs](#sounds-icons-and-packs)
- [Plug-ins](#plug-ins)
- [Configuration](#configuration)
- [Command-line interface](#command-line-interface)
- [AI assistants and MCP](#ai-assistants-and-mcp)
- [Updating](#updating)
- [Uninstalling](#uninstalling)
- [Troubleshooting and support](#troubleshooting-and-support)
- [Known limitations](#known-limitations)
- [Security](#security)
- [Development](#development)
- [Documentation](#documentation)
- [License](#license)

## Features

- **Browser-based editor.** Drag sounds onto keys, choose icons and edit settings; changes appear on the deck
  immediately. The editor is served locally and is reachable only from this PC.
- **AirPlay audio.** Play on HomePods and other AirPlay speakers, or on the PC's own output. Sounds can overlap, loop,
  toggle, play while a key is held, or fade out other music.
- **Pages and folders.** Organise keys into pages and phone-style folders, add keys that appear on every page, and
  switch pages automatically when a particular program is in the foreground.
- **Directional sound.** Give each layer of a scene its own speaker, so that rain comes from one room and footsteps
  from another.
- **Playlists.** Start a playlist, album or song from Spotify, Apple Music or YouTube with one key.
- **Dice.** Roll a d20, 3d6+2, 2d12 with Hope and Fear, or a pool of dice that counts successes.
- **Automation.** Hotkeys, typed text, mouse actions, media keys, opening programs and web pages, commands, web
  requests (for example to a smart-home hub), macros, random choices and on/off switches.
- **Live information.** Clocks, weather, PC load, timers and what is currently playing, on keys or on the side display.
- **Packs.** Share or import sounds, icons and complete layouts as a single zip file.
- **Plug-ins.** Add new kinds of keys with a short Python file; the editor builds the settings form automatically.
- **Command line and MCP server.** Every function is scriptable, with JSON output for tools and an MCP server for AI
  assistants.
- **Portable.** No installer. The program and everything you create live in one folder that can be moved to another
  location, another PC or a USB stick.

## Requirements

| Item | Requirement |
|---|---|
| Deck | Mirabox Stream Dock 293S V3: 15 LCD keys and a side display (USB ID `6603:1014`). Not needed while you set up your layout. |
| Operating system | Windows 10 or Windows 11, 64-bit. |
| Speakers | HomePods or other AirPlay speakers on the same network (optional). Without them, sound plays on the PC. |
| Python | Only for the setup edition: Python 3.12, 3.13 or 3.14, 64-bit. The portable edition includes its own. |

## Installation

Each [release](https://github.com/starshipoftheseus/streamdock-soundboard/releases/latest) provides two editions of
the same program.

### Portable edition (recommended)

1. Download `Stream-Dock-Soundboard-<version>-portable.zip` from the
   [latest release](https://github.com/starshipoftheseus/streamdock-soundboard/releases/latest).
2. Right-click the zip file and choose **Extract All**. Place the extracted folder somewhere permanent, such as
   Documents or a USB stick.
3. Close the manufacturer's Stream Dock app if it is running, including its icon in the notification area.
4. Double-click **Stream Dock Soundboard** (`Stream Dock Soundboard.exe`) in the folder. The editor opens in your
   browser.

Nothing is installed elsewhere on the PC: the program, its Python runtime and everything you create are kept in that
folder. To move the soundboard, move the folder.

> **Windows SmartScreen:** Windows may show "Windows protected your PC" because the executable is not code-signed
> (signing requires a paid annual certificate). If you downloaded the zip from this repository's releases, choose
> **More info** and then **Run anyway**. Alternatively, [build it yourself](docs/HOW-IT-WORKS.md#building-it).

### Setup edition (uses your own Python)

`Stream-Dock-Soundboard-<version>-setup.zip` contains the same program without the bundled executable and Python
runtime. It is a much smaller download and is the better choice if you want to modify the program or add Python
packages.

1. Extract the zip to a permanent folder.
2. Double-click **`setup.cmd`** and answer its prompts. It creates a virtual environment in the folder, downloads the
   required packages, searches for speakers and opens the editor.

If no suitable Python is found, `setup.cmd` offers to install Python 3.13 with `winget`. After moving the folder, run
`setup.cmd` again. In the setup edition, the Python interpreter referred to elsewhere in this documentation is
`.venv\Scripts\python.exe`.

## Getting started

1. **Find the notification-area icon.** The soundboard runs in the background with an icon next to the clock (it may
   be hidden behind the arrow). Click the icon to open the editor. Right-click it to stop all sounds, enable starting
   with Windows, or quit.
2. **Assign a sound to a key.** Click a key and choose an action, or drag a sound from the list on the left onto a key.
   You can also drag your own MP3, WAV, OGG or FLAC files from File Explorer into the editor.
3. **Connect HomePods.** Click **Speakers** at the top of the editor, then **Find speakers**. The PC must be on the
   same network as the speakers. In the Home app on your iPhone, open the home settings and set **Allow Speaker & TV
   Access** to **Anyone on the Same Network**. If Windows asks whether Python may access the network, allow it for
   private networks.
4. **Add more keys.** Create additional pages or folders, and optionally add previous/next page buttons at the bottom
   right.

The bundled example layout contains three pages (Ambience, Effects and PC) and one folder (Doors) that you can try out
and adapt.

### Working without a deck

The deck is not required to get started. The editor shows exactly how each page will look, and the **Press** button
tests a key. When you connect the deck, your layout appears on it.

## Built-in actions

| Action | Description |
|---|---|
| Sound | Plays once, toggles on and off, loops, plays while held, or plays as music that fades out other music. |
| Scene | Several sounds together, for example rain and wind with occasional thunder, optionally [each from its own speaker](docs/LAYOUTS.md#directional-sound). |
| Playlist | Starts a playlist, album or song from Spotify, Apple Music or YouTube, in its app or your browser. |
| Dice | Rolls a d20, 3d6+2, 2d12 with Hope and Fear, or a pool of dice that counts successes; further keys add or remove dice. |
| Timer, stopwatch | Counts down on the key and plays a sound at zero, or counts up. |
| Volume, stop all | Makes speakers louder or quieter, or sets a volume; stops every sound. |
| Hotkey, type text, mouse | Sends a key combination, types text, or clicks, drags and scrolls. |
| Media buttons, PC volume | Play/pause, next and previous track; the volume of the PC, its microphone or a single program. |
| Open, close | Opens a program, file, folder or web page; closes a program's windows. |
| Command, web request | Runs a command, or sends an HTTP request (for example to a smart-home hub). |
| Macro, random, switch | Several steps on one key (optionally repeated), one step chosen at random, or alternating on/off steps. |
| One after another; short, double and long press | Several uses for one key. |
| Switch layout | Puts a different layout on the deck. |
| Pages, page buttons | Additional pages of keys, with optional previous/next buttons; a page can open automatically while a given program is in the foreground. |
| Folders, keys on every page | Groups of keys behind a single key, shown with an icon or thumbnails of their contents; keys such as "Stop all" that appear on every page. |
| Clock, weather, PC load, now playing | Live information on keys or on the side display. The clock can show the time in other cities. |

For every action and its settings, see the [layout file reference](docs/LAYOUTS.md#all-actions).

## Sounds, icons and packs

Drag sound files into the editor, and use any image as a key icon; animated GIFs move on the key. Sounds are stored in `sounds/` and icons in
`icons/`.

A **pack** is a zip file containing sounds, icons and layouts. Export one to share your set-up, or import one created
by someone else. Zip files containing only sounds or only images are also accepted. See [Packs](docs/PACKS.md).

## Plug-ins

Plug-ins add new kinds of keys. Each plug-in is a folder in `plugins/` containing a `plugin.py` file;
[dice](plugins/dice/plugin.py) is included as an example. See the [plug-in development guide](docs/PLUGINS.md).

## Configuration

Most settings are changed in the editor, under **Speakers** and **Settings**. They are stored in `config.json` in the
program folder, which is created on first start. If you edit `config.json` by hand, run `soundboard restart`
afterwards. [`config.example.json`](config.example.json) shows the file's structure.

| Key | Default | Description |
|---|---|---|
| `port` | `8765` | Local port of the soundboard server (1024 to 65535). |
| `token` | generated | Secret that authorises requests to the server. Never share it. |
| `layout` | `"example"` | Active layout: the name of a file in `layouts/`, without `.json`. |
| `brightness` | `60` | Deck brightness in percent (1 to 100). |
| `deckOffMinutes` | `0` | Turn the deck's screens off after this many minutes without a key press (0 to 1440; 0 means never). |
| `latencyMs` | `500` | AirPlay buffer in milliseconds (250 to 2000). Lower is faster; higher is more robust on weak Wi-Fi. |
| `idleMinutes` | `15` | Release AirPlay speakers after this many minutes of silence so other devices can use them (0 to 1440; 0 keeps the connection open). |
| `defaultSpeaker` | `"local"` | Speaker used when a key does not name one: a speaker's name, `"random"` (a different one each time) or `"local"` (this PC). |
| `localVolume` | `100` | Volume of this PC's output (0 to 100). |
| `speakers` | `{}` | AirPlay speakers by name. Each may set `volume` (0 to 100, default 40), `mark` (one or two characters, or `up`, `down`, `left` or `right`, shown on keys that play there) and its own `latencyMs`. |

## Command-line interface

`soundboard.cmd` offers everything the editor does, and more. To use it, open the program folder in File Explorer,
type `cmd` in the address bar and press Enter, then run commands such as:

| Command | Description |
|---|---|
| `soundboard open` | Open the editor. |
| `soundboard status` | Show whether the server, deck and speakers are working. |
| `soundboard check` | List keys that cannot work, and why. |
| `soundboard test` | Play a test tone on each speaker. |
| `soundboard setup --speakers all` | Search for speakers again and save them. |
| `soundboard page-buttons` | Add previous/next page buttons at the bottom right. |
| `soundboard restart` | Restart the server, for example after editing `config.json` or adding a plug-in. |
| `soundboard autostart off` | Stop starting with Windows. |
| `soundboard --help` | List all commands. |

In PowerShell, use `.\soundboard.cmd`. Batch files cut arguments off at `&`, `|`, `<`, `>` and `^`, which are common
in web addresses; for such values use the editor, or run `python\python.exe -m soundboard` instead of `soundboard`.

Most commands accept `--json` for machine-readable output. Exit codes are `0` (success), `1` (problems found) and `2`
(the command could not be completed).

## AI assistants and MCP

An AI assistant can set up the soundboard with you. In the editor, open **Settings**, choose **Copy the message for an
assistant** and paste it into Claude or another assistant that supports MCP. The message explains how to connect to the
included MCP server (`soundboard mcp`), whose tools find your speakers, add your sounds, and view and edit keys. See
[Setting up with an AI assistant](docs/ASSISTANTS.md).

An assistant that can read files and run commands, such as Claude Code, can also simply be given this folder:
[AGENTS.md](AGENTS.md) contains its instructions.

> **Caution:** An assistant can change what your keys do and can act on the PC directly, including running commands,
> typing and opening programs. Review each action it requests before approving it, and check the keys it creates
> before relying on them.

## Updating

1. Right-click the notification-area icon and choose **Quit**.
2. Extract the new release and drag its `Stream Dock Soundboard` folder onto the location of the existing one. When
   Windows asks whether to replace files, confirm.

Your settings, layouts, sounds and plug-ins are not part of the release zip, so they are preserved.

For the setup edition (version 1.0.0 was distributed this way), do the same with the `streamdock-soundboard` folder,
then run `setup.cmd`. To switch between editions, run `soundboard uninstall` in the old folder and copy your own files
into the new one.

Your own files are `config.json`, `layouts/`, `sounds/`, and anything you added to `plugins/` and `icons/`.

## Uninstalling

1. In the editor, under **Settings**, clear **Start when I sign in to Windows** and **Show in the Start menu**.
2. Right-click the notification-area icon and choose **Quit**.
3. Copy any sounds and layouts you want to keep, then delete the program folder.

## Troubleshooting and support

Start with the [troubleshooting guide](docs/TROUBLESHOOTING.md). If that does not resolve the problem, open an
[issue](https://github.com/starshipoftheseus/streamdock-soundboard/issues) describing what you did, what happened and
what you expected. Do not attach `config.json`: it contains the secret token for your soundboard.

## Known limitations

- **Windows only.**
- **Only the Stream Dock 293S V3 (USB ID `6603:1014`) is supported and tested.** It is the only device the program
  looks for.
- AirPlay adds a short delay after each key press because the speaker buffers audio before playing. The first sound
  after a long pause takes longer while the speaker reconnects.
- Playlists play on this PC, not on the soundboard's speakers. Spotify and Apple Music offer no official way for a
  program like this to start one, so their apps are opened and told to play; an update to those apps can break this.
- Keyboard shortcuts, typed text and mouse actions do not reach windows running as administrator, or a locked PC.
- **Plug-ins, commands and imported layouts can run arbitrary code on your PC.** Use only those you trust, as with any
  other software.
- A layout file contains everything assigned to its keys, including typed text and any passwords in web requests.
  Review it before sharing.
- Key labels support most languages. Letters that join to their neighbours are shaped correctly only in Arabic script;
  scripts such as Devanagari (Hindi) are readable but not rendered perfectly.
- Plug-ins written for the manufacturer's software or for Elgato Stream Deck are not compatible.

## Security

The soundboard's server listens only on `127.0.0.1` and requires the secret token from `config.json` for every request
except the editor's empty page and `/status`. The program writes only inside its own folder, apart from the optional
Start menu and startup shortcuts. Weather keys send the name of the place to [Open-Meteo.com](https://open-meteo.com/) (data licensed
under CC BY 4.0, free for non-commercial use); without such a key it is never contacted. Details are in [How it works](docs/HOW-IT-WORKS.md#security).

## Development

The program is written in Python 3.12+ and uses only the standard library and the packages pinned in
`requirements.txt`. After running `setup.cmd` in a clone of this repository, run the tests with:

```
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -B -m pytest tests -q
```

The tests never use a real deck, speaker or keyboard. Architecture, the USB protocol, the build process and the release
procedure are described in [How it works](docs/HOW-IT-WORKS.md).

## Documentation

| Document | Contents |
|---|---|
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Solutions to common problems with the deck, keys, sound and first start. |
| [Layout file reference](docs/LAYOUTS.md) | The layout file format and every built-in action with its settings. |
| [Setting up with an AI assistant](docs/ASSISTANTS.md) | Connecting an assistant through MCP, and what it can do. |
| [Packs](docs/PACKS.md) | Importing, exporting and creating packs. |
| [Plug-in development guide](docs/PLUGINS.md) | Writing new kinds of keys in Python. |
| [How it works](docs/HOW-IT-WORKS.md) | Architecture, USB protocol, security model, testing and building. |
| [AGENTS.md](AGENTS.md) | Instructions for AI assistants, including MCP setup. |

## License

Released under the [MIT License](LICENSE). Third-party components and their licences are listed in
[THIRD_PARTY.md](THIRD_PARTY.md).
