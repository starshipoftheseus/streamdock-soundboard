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

**A playlist opens but doesn't start.**
It plays in the app or the browser on this PC, and those decide. YouTube: let the site play sound by itself (in Chrome or
Edge: the icon left of the address, "Site settings", Sound: Allow). Spotify: be signed in; free accounts can be limited.
Apple Music: the soundboard presses its Play button, which only works while its window can be opened and the PC isn't locked.
Without the app, the web page opens and you press play there.

**A key for the volume of one program says it isn't playing.**
Windows only has a volume for a program that is using sound. Start something in it first. The name is that of its file, as
Task Manager shows it under Details.

## The editor and the server

**The page says to open it from the soundboard.**
It needs a secret that only this PC knows. Click the soundboard's icon next to the clock, or start the program again.

**The server doesn't start.**
Look in `logs/server.log`. If it says the port is already used, change `"port"` in `config.json` to another number
(for example 8766), then `soundboard start`. A message about `config.json` says which line or setting to fix;
[config.example.json](../config.example.json) shows the shape.

**"Another copy of the soundboard is running".**
Two folders with a soundboard can't share a port and a deck. Run `soundboard stop` in the other folder. If it is
gone, or its `config.json` was deleted, sign out of Windows and in again.

**You moved the folder.**
Start the program once from its new place: "Start with Windows" and the Start menu entry then follow by themselves. If
Windows asks again whether Python may use your network, allow it: for Windows it is a new program.

**There is no icon next to the clock.**
Look behind the small arrow there; you can drag the icon out of it. If the soundboard isn't running, double-click
`Stream Dock Soundboard.exe`.

## Starting for the first time

**"Windows protected your PC".**
Windows says this about programs it doesn't know that aren't signed. If you got the zip from the
[project's own page](https://github.com/starshipoftheseus/streamdock-soundboard/releases), choose "More info" and "Run
anyway". On a PC with **Smart App Control** switched on there is no such choice, and the program can't be used.

**"The files that belong to this program aren't next to it", or "This is still inside the zip".**
Right-click the zip, choose "Extract All", and start the program in the folder that makes. The exe can't be used on its
own; to have it somewhere else, for example on your desktop, make a shortcut to it.

**"Can't write to it".**
The program keeps your settings in its own folder. Move the whole folder out of `Program Files`, or off a stick that
is write-protected.

**A virus scanner takes a file away.**
Unzip the program again and tell the scanner to allow the folder. If you'd rather not, [build it
yourself](HOW-IT-WORKS.md#building-it), or use the setup version, which has no exe.

**The setup version: `setup.cmd` stops.**
Without Python, install Python 3.13 (64-bit) from <https://www.python.org/downloads/> and run it again. If the packages
can't be installed, check the internet connection (a company proxy or virus scanner can block it). If it still doesn't
load, delete the `.venv` folder and run `setup.cmd` again; also do that after moving the folder.

When you report a problem, send the output of `soundboard status` and the last lines of `logs/server.log`. Look
through them first: they can contain names of your speakers and files. Never send `config.json`.
