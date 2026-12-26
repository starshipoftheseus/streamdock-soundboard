# Packs

A pack is an ordinary zip file with sounds, pictures and layouts, for example all sounds for a game night together
with the keys that play them.

## Install one

In the editor, drop the zip on the page, or use the menu next to the layout's name: "Import...". On the command line:

```
soundboard import-pack "Game night.zip"
```

- Sounds go to `sounds/<pack>/`, pictures to `icons/<pack>/`. They never mix with yours, and to remove a pack you
  delete those two folders.
- A layout is added next to yours, under a free name. It only goes on the deck when you choose it.
- Keys that name a speaker you don't have use your default speaker.
- What can't be used is left out, and you are told what and why.

**A layout from somebody else can run commands and press keys on your PC once you use it.** The editor and the
command line list what it does before you do. A pack can't bring plug-ins; those you add to `plugins/` yourself.

Any zip with sounds (mp3, wav, ogg, flac) or pictures (png, jpg, webp, gif, bmp) works, also one that wasn't made for
this program. Pictures of about 200 x 200 pixels with a transparent background look best.

## Make one

In the editor: the menu next to the layout's name, "Export...", with its sounds and icons. On the command line:

```
soundboard export-pack "Game night" "Game night.zip"
```

It holds the layout and every sound and icon that it uses, except those everybody has already. Speakers are left out:
keys that name one of yours use the default speaker of whoever installs it.

Before you share it:

- **It holds everything on the keys**: typed text, commands, addresses, and passwords in web requests.
- **Only share sounds and pictures you made or are allowed to share.** Sounds from films, games and records usually
  belong to somebody.

By hand it is just as easy. Put what you have in a folder and zip it; the zip's name becomes the pack's name:

```
Game night.zip
  sounds/   bells/big bell.mp3 ...      played as "bells/big bell.mp3" in the layout
  icons/    dragon.png ...              "icon": "dragon" in the layout
  layouts/  Game night.json             optional
  README.txt, LICENSE                   optional: who made it, and what others may do with it
```

While it is installed, the names in the layout change to `Game night/bells/big bell.mp3` and `Game night/dragon`.
