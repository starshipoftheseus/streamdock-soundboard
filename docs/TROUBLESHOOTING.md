# When something doesn't work

Start here. Open the soundboard's folder in Explorer, click the address bar, type `cmd` and press Enter. In the black
window, type:

```
soundboard status
soundboard check
```

`status` says whether the server runs, whether the deck is connected and what is wrong. `check` lists keys that can't
work. (In PowerShell write `.\soundboard.cmd`.) Details are in the `logs/` folder: `server.log`, and
`supervisor.log` when it doesn't start at all.

## The deck

**It stays dark, or shows its own pictures.**
Close the maker's Stream Dock app, also in the tray next to the clock, and stop it from starting with Windows
(Windows Settings, Apps, Startup). Only one program can use the deck. Then run `soundboard status`: if the server
isn't running, `soundboard start`.

**"Not connected".**
Plug the deck straight into the PC with its own cable, try another USB port, and wait a few seconds. Only the Stream
Dock 293S V3 (USB 6603:1014) is supported; other models are not found.

**The screens are off but the keys work.**
A "Deck off" key, or the setting "Turn the deck's screen off after", did that. Press any key once.

## Keys

**A key shows `!`.**
Press it: the editor (and `soundboard check`) says why. Usual reasons: a sound file was moved, a speaker was renamed,
a plug-in is missing.

**A page button or another key for every page is missing on one page.**
That page has its own key in the same place, which goes first. In folders, "next page" and "previous page" are left
out; a folder has a Back key.

**A hotkey or typed text does nothing.**
Windows doesn't let a normal program type into windows that run as administrator, or into a locked PC. Some games
ignore simulated keys.

## Sound

**A HomePod isn't found, or refuses.**
In the Home app set **Allow Speaker & TV Access** to **Anyone on the Same Network**. The PC and the speaker must be on
the same network (not a guest network). A VPN can hide the speakers. If Windows asked whether Python may use your
network and you said no, allow it for private networks in the Windows firewall settings. Then
`soundboard speakers` lists what can be seen, and `soundboard setup --speakers all` saves them.

**You renamed a speaker.**
Run `soundboard setup --speakers all` again, and check the keys that name a speaker.

**There is a delay.**
AirPlay collects sound before playing it. The default is half a second; "Speaker delay (latency)" in the editor's
settings can go from 250 to 2000 ms. Lower is quicker, higher survives weak Wi-Fi. A speaker follows this unless it has
its own `"latencyMs"` in `config.json`.

**Sound cuts out or stutters.**
Raise the speaker delay (try 1000 ms), and move the speaker or the PC closer to the router.

**The first sound after a while is slow.**
The soundboard lets go of a speaker after some minutes without sound, so others can use it. "Let go of speakers
after" in the editor's settings changes that; 0 keeps the connection all the time.

**Nothing from this PC.**
Check the Windows volume mixer, which output device is selected, and the volume of "This PC" under Speakers in the
editor.

## The editor and the server

**The page says to open it from the soundboard.**
It needs a secret that only this PC knows. Use "Stream Dock Soundboard" in the Start menu, or `soundboard open`.

**The server doesn't start.**
Look in `logs/server.log`. If it says the port is already used, change `"port"` in `config.json` to another number
(for example 8766), then `soundboard start`. A message about `config.json` says which line or setting to fix;
[config.example.json](../config.example.json) shows the shape.

**"Another copy of the soundboard is running".**
Two folders with a soundboard can't share a port and a deck. Run `soundboard stop` in the other folder. If it is
gone, or its `config.json` was deleted, sign out of Windows and in again.

**You moved the folder.**
Run `setup.cmd` again. It repairs the Python set-up and points the Start menu and startup entries to the new place.

## Setup

**No Python.** Install Python 3.13 (64-bit) from <https://www.python.org/downloads/> and run `setup.cmd` again.

**The packages couldn't be installed.** Check the internet connection (a company proxy or virus scanner can block it)
and run `setup.cmd` again. If the folder's path is very long, move the folder somewhere shorter.

**It still doesn't load.** Delete the `.venv` folder and run `setup.cmd` again.

When you report a problem, send the output of `soundboard status` and the last lines of `logs/server.log`. Look
through them first: they can contain names of your speakers and files. Never send `config.json`.
