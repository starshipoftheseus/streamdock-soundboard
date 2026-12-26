# Stream Dock Soundboard

Turns a Mirabox Stream Dock 293S V3 into a deck for sounds on your HomePods, keyboard shortcuts, macros and pages of
keys, without the maker's app.

**Not made by or connected to MiraBox or Apple.**

![The editor in the browser: the keys of the deck in the middle, actions and sounds on the left, settings on the right](docs/editor.png)

## What you need

- A Stream Dock 293S V3: 15 keys with little screens and a side display (USB id 6603:1014).
- A PC with Windows 10 or 11 (64-bit).
- HomePods or other AirPlay speakers if you want sound in the room. Without them, sounds play on the PC.

## Start

1. Download `Stream-Dock-Soundboard-…-portable.zip` from the [latest release](https://github.com/starshipoftheseus/streamdock-soundboard/releases/latest),
   right-click it and choose "Extract All". Put the folder where it can stay, for example in Documents, or on a USB
   stick.
2. Close the maker's Stream Dock app if you have it, also in the tray next to the clock.
3. Double-click **Stream Dock Soundboard** (the `.exe`) in the folder. The editor opens in your browser.

There is nothing to install: everything the program needs is in that folder, and everything you make stays in it. To
move to another place or another PC, move the folder.

**Windows may warn you** ("Windows protected your PC"), because the program isn't signed; that takes a certificate that
costs money every year. If you downloaded it from this page, choose "More info" and "Run anyway". You can also
[build it yourself](docs/HOW-IT-WORKS.md#building-it).

### The other download: with your own Python

`Stream-Dock-Soundboard-…-setup.zip` is the same program without the exe: a much smaller download that uses the Python on
your PC (3.12 to 3.14, 64-bit), which is what you want for changing the program or adding Python packages. Unzip it to a
folder where it can stay, double-click **`setup.cmd`** and answer its questions. It downloads the packages it needs into the
folder, looks for your speakers and opens the editor. After moving that folder, run `setup.cmd` again. In the commands
below, its Python is `.venv\Scripts\python.exe`.

## The first five minutes

1. **The icon next to the clock** (perhaps behind the small arrow) shows that the soundboard is running. Click it to open
   the editor, a page in your browser that only this PC can reach. Right-click it to stop all sounds, to start with
   Windows, or to quit.
2. **Put a sound on a key**: click a key and choose what it does, or drag a sound from the list on the left onto it.
   Your own mp3, wav, ogg or flac files can be dragged in from Explorer. Changes show on the deck at once.
3. **HomePods**: click "Speakers" at the top, then "Find speakers". The PC must be on the same network as they are. In
   the Home app on your iPhone, open the home settings and set **Allow Speaker & TV Access** to **Anyone on the Same
   Network**. If Windows asks whether Python may use your network, allow it for private networks.
4. **More room**: add pages or folders (like on a phone), and page buttons at the bottom right if you like them.

The example layout has three pages (Ambience, Effects, PC) and a folder (Doors) to try and to change.

## What keys can do

| Key | What happens |
|---|---|
| Sound | Plays once, on and off, on repeat, while held, or as music that fades out other music |
| Scene | Several sounds together, for example rain, wind and now and then thunder |
| Timer | Counts down on the key, with a sound at zero |
| Volume, stop all | Speakers louder or quieter; everything quiet |
| Hotkey, type text | Presses a key combination or types for you |
| Media buttons | Play, pause, skip, the PC's volume |
| Open | A program, file, folder or web page |
| Command, web request | Runs a command, or talks to a smart home |
| Macro, random, switch | Several steps on one key, one of several at random, or on and off |
| Pages, page buttons | More keys, with previous and next at the bottom right; a page can also appear while a program is in front |
| Folders, keys on every page | Several keys behind one, with an icon or small pictures of what's inside; "Stop all" everywhere |
| Clock, PC load, now playing | Live information, also on the side display |

All of them with their settings: [docs/LAYOUTS.md](docs/LAYOUTS.md).

## No deck yet?

You don't need it to get started. Start the program and set everything up in the editor: it shows the deck as it
will look, and a click on "Press" tries a key. When you plug the deck in, your keys appear on it.

## Your own sounds and icons, and packs

Drag sound files into the editor, and choose any picture as an icon. A **pack** is a zip with sounds, icons and layouts:
export one to share your set-up, or import one that somebody else made. Zips with only sounds or only icons work too.
[More about packs](docs/PACKS.md).

## Plug-ins

A plug-in adds new kinds of keys. It is a folder in `plugins/` with a small Python file; [dice](plugins/dice/plugin.py)
is an example. [How to write one](docs/PLUGINS.md).

## Let an AI assistant set it up

Give an assistant that can work with files and run commands (Claude Code, for example) this folder and tell it what
you want on your keys. [AGENTS.md](AGENTS.md) tells it how. There is also an MCP server (`soundboard mcp`) with tools
to look at the deck and change keys; the set-up for it is in [AGENTS.md](AGENTS.md#mcp).

The assistant can change what your keys run, and it can also act on this PC right away: run commands, type and open
programs. Read what it asks to do before you allow it, and look at the keys it made before you rely on them.

## Command line

`soundboard.cmd` does what the editor does, and more. Open the folder in Explorer, click the address bar, type `cmd`
and press Enter; then type one of these:

```
soundboard open                    the editor
soundboard status                  is everything working?
soundboard test                    a ding on each speaker
soundboard setup --speakers all    look for speakers again
soundboard page-buttons            previous and next page at the bottom right
soundboard restart                 after changing config.json or adding a plug-in
soundboard autostart off           don't start with Windows
soundboard --help                  everything else
```

In PowerShell write `.\soundboard.cmd`. If a value has a `&`, `|`, `<`, `>` or `^` in it, as web addresses often do, use the
editor, or write `python\python.exe -m soundboard` instead of `soundboard`.

## Update

Right-click the icon next to the clock and choose "Quit". Unzip the new version, and drag its `Stream Dock Soundboard`
folder to where the old one is, so that Windows asks to replace the files; say yes. Your settings, layouts, sounds and
plug-ins aren't in the zip, so they stay as they are.

With the setup version (1.0.0 was one), do the same with its folder `streamdock-soundboard`, and then double-click
`setup.cmd`. To change from one version to the other, run `soundboard uninstall` in the old folder and copy what is yours
into the new one.

What is yours: `config.json`, `layouts/`, `sounds/`, and what you added to `plugins/` and `icons/`.

## Uninstall

1. In the editor, under "Settings", untick "Start when I sign in to Windows" and "Show in the Start menu".
2. Right-click the icon next to the clock and choose "Quit".
3. Copy your own sounds and layouts out of the folder if you want to keep them, and delete the folder.

## Something wrong, or an idea?

First look in [When something doesn't work](docs/TROUBLESHOOTING.md). Otherwise open an
[issue](https://github.com/starshipoftheseus/streamdock-soundboard/issues) and say what you did, what happened and what you expected. Leave your `config.json` out of it: it
holds the key to your soundboard.

## Limits

- **Windows only.**
- **Only the Stream Dock 293S V3 (USB 6603:1014) is tested**, and it is the only deck the program looks for.
- On HomePods there is a short delay after a key press, because AirPlay collects sound before playing it. The first
  sound after a long pause takes longer while the speaker connects.
- Keyboard shortcuts don't reach windows that run as administrator, or a locked PC.
- **Plug-ins, commands and imported layouts can run anything on your PC.** Only use ones you trust, the same as with
  any program.
- A layout file holds everything on its keys, including typed text and passwords in web requests. Check it before you
  give it to someone.
- Labels can be in most languages, but letters that change shape next to each other are only joined in Arabic writing;
  Hindi, for example, is readable but not perfect.
- Plug-ins made for the maker's app or for Elgato decks don't work here.

## More

- [When something doesn't work](docs/TROUBLESHOOTING.md)
- [Layout files](docs/LAYOUTS.md)
- [Packs](docs/PACKS.md)
- [How it works](docs/HOW-IT-WORKS.md)
- [MIT licence](LICENSE), and [other people's work](THIRD_PARTY.md)
