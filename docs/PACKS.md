# Packs

A pack is an ordinary zip file containing sounds, images and layouts, for example all the sounds for a game night
together with the keys that play them.

## Importing a pack

In the editor, drop the zip file onto the page, or choose **Import...** from the menu next to the layout's name. From
the command line:

```
soundboard import-pack "Game night.zip"
```

When a pack is imported:

- Sounds are placed in `sounds/<pack>/` and images in `icons/<pack>/`. They are kept separate from your own files; to
  remove a pack, delete those two folders.
- Each layout is added alongside your own under an unused name. It is only shown on the deck when you select it.
- Keys that refer to a speaker you do not have use your default speaker instead.
- Anything that cannot be used is skipped, and you are told what was skipped and why.

> **Warning:** A layout from someone else can run commands and press keys on your PC once you use it. The editor and
> the command line list what its keys do before you switch to it. Packs cannot include plug-ins; those must be added
> to `plugins/` manually.

Any zip containing sounds (MP3, WAV, OGG, FLAC) or images (PNG, JPG, WebP, GIF, BMP) can be imported, including ones
not made for this program. Images of about 200 x 200 pixels with a transparent background give the best results.

## Exporting a pack

In the editor, choose **Export...** from the menu next to the layout's name to export it with its sounds and icons.
From the command line:

```
soundboard export-pack "Game night" "Game night.zip"
```

The pack contains the layout and every sound and icon it uses, except those included with the program. Speakers are
not included: keys that refer to one of your speakers use the default speaker of whoever imports the pack.

Before sharing a pack:

- **Check its contents.** It includes everything assigned to the keys: typed text, commands, web addresses, and any
  passwords in web requests.
- **Share only sounds and images you created or have permission to share.** Sounds from films, games and recordings
  are usually protected by copyright.

## Creating a pack by hand

Place your files in a folder with the structure below and zip it. The zip file's name becomes the pack's name.

```
Game night.zip
  sounds/   bells/big bell.mp3 ...      referenced as "bells/big bell.mp3" in the layout
  icons/    dragon.png ...              referenced as "icon": "dragon" in the layout
  layouts/  Game night.json             optional
  README.txt, LICENSE                   optional: the author, and how others may use the contents
```

Once imported, the names in the layout are prefixed with the pack's name, for example
`Game night/bells/big bell.mp3` and `Game night/dragon`.
