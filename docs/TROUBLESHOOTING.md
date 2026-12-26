# Troubleshooting

This guide covers the most common problems and how to resolve them.

## First steps

Open the soundboard's folder in File Explorer, type `cmd` in the address bar and press Enter. In the Command Prompt
window, run:

```
soundboard status
soundboard check
```

- `status` reports whether the server is running, whether the deck is connected, and any other problems.
- `check` lists keys that cannot work, and why.

In PowerShell, use `.\soundboard.cmd` instead of `soundboard`. Detailed logs are in the `logs/` folder: `server.log`,
and `supervisor.log` if the program does not start at all.

## The deck

**The deck stays dark or shows its own start screen.**
Close the manufacturer's Stream Dock app, including its icon in the notification area, and prevent it from starting
with Windows (Windows Settings > Apps > Startup). Only one program can use the deck at a time. Then run
`soundboard status`; if the server is not running, run `soundboard start`.

**Status shows "Not connected".**
Connect the deck directly to the PC with its own cable, try a different USB port, and wait a few seconds. Only the
Stream Dock 293S V3 (USB ID `6603:1014`) is supported; other models are not detected.

**The screens are off, but the keys still work.**
A "Turn the screens off" key, or the setting "Turn the deck's screen off after", switched them off. Press any key once
to switch them back on.

## Keys

**A key shows `!`.**
Press it: the editor (and `soundboard check`) explains the problem. Common causes are a sound file that was moved, a
speaker that was renamed, or a plug-in that is missing.

**A page button or another every-page key is missing on one page.**
That page has its own key in the same position, which takes precedence. Inside folders, the "next page" and
"previous page" keys are omitted; folders have a Back key instead.

**A hotkey or typed text has no effect.**
Windows does not allow normal programs to send input to windows running as administrator, or to a locked PC. Some
games also ignore simulated key presses.

## Sound

**A HomePod is not found or refuses to connect.**
- In the Home app, set **Allow Speaker & TV Access** to **Anyone on the Same Network**.
- Make sure the PC and the speaker are on the same network (not a guest network). A VPN can also hide speakers.
- If you declined when Windows asked whether Python may access the network, allow it for private networks in the
  Windows Firewall settings.

Then run `soundboard speakers` to list the speakers the PC can see, and `soundboard setup --speakers all` to save them.

**A speaker was renamed.**
Run `soundboard setup --speakers all` again, and check any keys that refer to the speaker by name.

**There is a delay before sounds play.**
AirPlay buffers audio before playing it. The default buffer is 500 ms; the editor's "Speaker delay (latency)" setting
accepts 250 to 2000 ms. Lower values respond faster; higher values cope better with weak Wi-Fi. Each speaker uses this
value unless it has its own `"latencyMs"` in `config.json`.

**Sound drops out or stutters.**
Increase the speaker delay (try 1000 ms), and move the speaker or the PC closer to the router.

**The first sound after a while is slow.**
After a period of silence the soundboard releases each speaker so other devices can use it, and reconnecting takes a
moment. The editor's "Let go of speakers after" setting controls this; 0 keeps the connection open permanently.

**No sound from the PC.**
Check the Windows volume mixer, the selected output device, and the volume of "This PC" under **Speakers** in the
editor.

**A playlist opens but does not start.**
Playlists play in the app or browser on this PC. YouTube: allow the site to play sound automatically (in Chrome or
Edge, the icon to the left of the address, **Site settings**, **Sound**: **Allow**). Spotify: sign in to the app; free
accounts may be limited. Apple Music: the soundboard presses the app's Play button, which works only while its window
can be opened and the PC is not locked. If the app is not installed, the web page opens and you start playback there.

**A volume key for one program says it is not playing.**
Windows has a volume only for programs that are using sound, so start playback in that program first. Use the
program's file name, as shown in Task Manager under **Details**.

## The editor and the server

**The editor page says to open it from the soundboard.**
The editor requires a secret that only this PC knows. Click the soundboard's notification-area icon, or start the
program again.

**The server does not start.**
Check `logs/server.log`. If the port is already in use, change `"port"` in `config.json` to another number (for
example `8766`), then run `soundboard start`. If the log reports a problem with `config.json`, it names the line or
setting to correct; [config.example.json](../config.example.json) shows the expected structure.

**"Another copy of the soundboard is running".**
Two soundboard folders cannot share a port and a deck. Run `soundboard stop` in the other folder. If that folder no
longer exists, or its `config.json` was deleted, sign out of Windows and sign in again.

**The folder was moved.**
Start the program once from its new location; the "Start with Windows" and Start menu shortcuts update automatically.
If Windows asks again whether Python may access the network, allow it, since Windows treats it as a new program.

**There is no icon in the notification area.**
Check behind the arrow next to the clock; you can drag the icon out from there. If the soundboard is not running,
double-click `Stream Dock Soundboard.exe`.

## First start

**"Windows protected your PC".**
Windows shows this warning for unsigned programs it does not recognise. If you downloaded the zip from the
[project's releases page](https://github.com/starshipoftheseus/streamdock-soundboard/releases), choose **More info**
and then **Run anyway**. On a PC with **Smart App Control** enabled, this option is not available and the program
cannot be used.

**"The files that belong to this program aren't next to it" or "This is still inside the zip".**
Right-click the zip, choose **Extract All**, and start the program from the extracted folder. The executable cannot run
on its own; to start it from elsewhere, such as the desktop, create a shortcut to it.

**"Can't write to it".**
The program stores its settings in its own folder. Move the folder out of `Program Files`, or off a write-protected
USB stick.

**Antivirus software quarantines a file.**
Extract the program again and add an exclusion for its folder. Alternatively, [build it
yourself](HOW-IT-WORKS.md#building-it), or use the setup edition, which has no executable.

**Setup edition: `setup.cmd` stops.**
- If Python is not installed, install Python 3.13 (64-bit) from <https://www.python.org/downloads/> and run
  `setup.cmd` again.
- If the packages cannot be installed, check the internet connection; a corporate proxy or antivirus software can
  block downloads.
- If the program still does not load, delete the `.venv` folder and run `setup.cmd` again. Do the same after moving the
  folder.

## Reporting a problem

When you [open an issue](https://github.com/starshipoftheseus/streamdock-soundboard/issues), include the output of
`soundboard status` and the last lines of `logs/server.log`. Review them first, as they may contain the names of your
speakers and files. Never share `config.json`: it contains your soundboard's secret token.
