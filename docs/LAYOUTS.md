# Layout file reference

A layout defines what every key does. The editor writes layout files for you; this reference is for writing them by
hand or with an AI assistant.

Each layout is a file `layouts/<name>.json`. The name must start with a letter or digit and may contain only letters,
digits, spaces, `-` and `_` (60 characters at most). The active layout is set by `"layout"` in `config.json`
(`soundboard use <name>`). The running soundboard picks up changes to the layout file within a second. The layout you
start with, [example](../soundboard/example-layout.json), demonstrates most of the available features.

## Example

```json
{
  "pages": [
    {
      "name": "Main",
      "keys": {
        "1": {"action": "sound", "label": "Rain", "icon": "rain", "settings": {"files": ["demo/rain.wav"], "mode": "loop"}},
        "2": {"action": "folder", "icon": "bell", "settings": {"page": "Bells"}}
      }
    },
    {
      "name": "PC",
      "apps": ["spotify.exe"],
      "keys": {
        "1": {"action": "media", "label": "Play pause", "settings": {"button": "play-pause"}}
      }
    },
    {
      "name": "Bells",
      "folder": true,
      "keys": {
        "1": {"action": "sound", "label": "Bell", "icon": "bell", "settings": {"files": ["demo/bell.wav"]}}
      }
    }
  ],
  "everyPage": {
    "14": {"action": "page", "settings": {"page": "previous"}},
    "15": {"action": "page", "settings": {"page": "next"}}
  },
  "side": {"1": {"action": "now-playing"}, "2": {"action": "page-name"}, "3": {"action": "clock"}}
}
```

This layout has two pages with page buttons at the bottom right, and a folder of bells on key 2 of the first page.
Layout files are plain JSON saved as UTF-8: comments and trailing commas are not allowed.

## Top-level structure

| Field | Description |
|---|---|
| `pages` | Required. A list of pages and folders, containing at least one page. The first page is shown at start-up. |
| `everyPage` | [Keys on every page](#keys-on-every-page), written in the same way as a page's `keys`. |
| `side` | The three areas of the side display, `"1"` to `"3"` from the top. They are the same on every page. |

## Pages

| Field | Description |
|---|---|
| `name` | Required. At most 40 characters, and unique among all pages and folders. `*`, `next`, `previous` and `back` are reserved. |
| `keys` | The keys, by number. A missing number is an empty key. |
| `apps` | Program names such as `["spotify.exe"]`. While one of them is in the foreground, the deck shows this page, and returns afterwards. |
| `folder` | `true` makes the page a [folder](#folders). |

Keys are numbered row by row, as you look at the deck:

```
 1   2   3   4   5
 6   7   8   9  10
11  12  13  14  15
```

## Keys

| Field | Description |
|---|---|
| `action` | Required. What the key does: one of the action IDs listed below, or `<plug-in folder>.<id>` for a plug-in. |
| `settings` | The action's settings. Any setting left out uses its default. |
| `label` | The text on the key. If omitted, there is no text, except that "Go to page" and folder keys show the name of their destination. `""` means no text. |
| `icon` | The name of an image in `icons/`, without `.png`, `.jpg` or `.gif` (a GIF can be animated); `"Pack/name"` for one in a subfolder. `""` means no icon. If omitted, the action's default icon is used (for "Go to page", an arrow pointing in the direction it goes). |
| `color` | A colour such as `"#3498DB"`. If omitted, the action's default colour is used. |
| `labelAt` | Position of the label: `"top"`, `"middle"` or `"bottom"`. If omitted, it is placed below the icon, or in the middle if there is no icon. |
| `labelSize` | `"small"`, `"normal"` or `"large"`. |
| `labelColor` | Colour of the label, such as `"#F1C40F"`. If omitted, it is white. |

No other fields are allowed in a key: everything the action needs belongs in `settings`.

## Keys on every page

A key in `everyPage` appears on every page, in the same position. If a page has its own key in that position, the
page's key takes precedence on that page only.

For example, previous/next page buttons at the bottom right:

```json
"everyPage": {
  "14": {"action": "page", "settings": {"page": "previous"}},
  "15": {"action": "page", "settings": {"page": "next"}}
}
```

Without a `label`, these keys show the name of the page they lead to. `soundboard page-buttons` adds them for you.

## Folders

A folder is a set of keys behind a single key, like a folder on a phone. It is written as a page with
`"folder": true`, and opened by a key with the `folder` action:

```json
{"action": "folder", "icon": "bell", "settings": {"page": "Bells"}}
```

The key shows one large icon with a small folder badge, so choose an `icon` that indicates what is inside (without
one, a plain folder icon is shown). With `"show": "inside"` in its settings, the key instead shows thumbnails of the
first six keys in the folder.

A folder automatically gets a Back key on its last free key (normally 15, at the bottom right), unless one of its keys
already goes `"back"`. This Back key is not written in the file. "Next page" and "previous page" skip folders, and such
keys in `everyPage` are omitted inside folders; other every-page keys still appear. A folder so full that there is no
way out is reported as a problem.

## Errors

A file that is not a valid layout (invalid JSON, an unknown field at the top level or in a page, or a key number that
does not exist) is not loaded: the deck keeps showing the previous layout and the editor explains why. An error inside
a single key (a missing sound, an unknown setting, or a speaker you do not have) disables only that key: it shows `!`
and explains the problem when pressed. `soundboard check` lists every problem.

## Setting types

| Type | Value to write |
|---|---|
| text | A string. |
| number | A number, without quotes. |
| true / false | `true` or `false`. |
| choice | One of the listed strings. |
| hotkey | Keys joined with `+`, such as `"ctrl+shift+m"` or `"win+d"`. |
| path | A file, folder, program or web address. In JSON, write each `\` as `\\`, or use `/`. |
| sounds | A list of files relative to the `sounds/` folder, such as `["demo/rain.wav"]` (a single file may also be written as a plain string). MP3, WAV, OGG or FLAC. Files outside `sounds/` are not allowed. |
| speaker | `"default"`, `"local"` (this PC), `"random"` (a different speaker each time, never the same one twice in a row), `"all"`, a speaker's name, or a list of these. |
| page | The name of a page or folder, `"next"`, `"previous"` or `"back"`. |
| folder | The name of a folder. |
| layout | The name of a layout. |
| steps | A list of `{"action": "...", "settings": {...}}` objects, run in order. Steps can contain further steps, up to 5 levels deep. |
| list | A list of objects, each with the settings shown beneath it. |

A setting marked "Only when ..." is ignored unless that condition is met.

## Scenes, macros and switches

These three actions contain lists in their settings:

```json
{"action": "scene", "label": "Storm", "settings": {"layers": [
  {"files": ["demo/rain.wav"]},
  {"files": ["demo/thunder.wav"], "loop": false, "at": 4, "every": 8, "everyMax": 20}
]}}
```

```json
{"action": "macro", "label": "Fanfare", "settings": {"steps": [
  {"action": "sound", "settings": {"files": ["demo/airhorn.wav"]}},
  {"action": "wait", "settings": {"seconds": 2}},
  {"action": "sound", "settings": {"files": ["demo/bell.wav"]}}
]}}
```

```json
{"action": "switch", "label": "Lamp", "settings": {
  "on": [{"action": "web-request", "settings": {"method": "POST", "url": "http://lamp.example.com/on"}}],
  "off": [{"action": "web-request", "settings": {"method": "POST", "url": "http://lamp.example.com/off"}}]
}}
```

A timer requires at least one second in total across `minutes` and `seconds`.

## Directional sound

With speakers in different places, each layer of a scene can play on its own speaker: rain at the window, wind in the
hall, and footsteps that move from one room to the next. `at` is the number of seconds before a layer starts.

```json
{"action": "scene", "label": "Somebody comes", "icon": "steps", "settings": {"layers": [
  {"files": ["demo/rain.wav"], "speaker": "Kitchen", "volume": 40},
  {"files": ["demo/wind.wav"], "speaker": "Hall", "volume": 40},
  {"files": ["demo/door-knock-1.wav"], "loop": false, "at": 3, "speaker": "Hall"},
  {"files": ["demo/door-knock-2.wav"], "loop": false, "at": 6, "speaker": "Kitchen"}
]}}
```

`"speaker"` can also be a list of speakers, or `"random"`, which picks a different speaker each time, never the same one
twice in a row, so that something seems to move from room to room. Speakers start within a fraction of a second of each
other, but not exactly together: this is suited to rooms and directions, not to stereo.

## All actions

`soundboard actions` prints the same list, including any installed plug-ins.

<!-- actions:start (made by tools/make_docs.py, don't edit by hand) -->

### Sound

#### `now-playing`: Now playing

Shows what is playing and where. Meant for the side display.
New keys get the icon `music` and the colour `#16A085`. It can go on the side display.

No settings.

#### `playlist`: Play a playlist

Start a playlist, album or song on Spotify, Apple Music or YouTube. It plays on this PC, in that app or your browser.
New keys get the icon `list` and the colour `#1DB954`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `link` | text |  | In the app or on the website, choose "Share" and then "Copy link". Spotify, Apple Music, YouTube and YouTube Music work. Required. |

#### `scene`: Play a scene

Starts several sounds together, for example rain, wind and now and then thunder. Press again to stop them all.
New keys get the icon `scene` and the colour `#5DADE2`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `layers` | list |  | Required. |
| `fade` | number | `1.5` | From 0 to 30 s. |

Each object in `layers` has:

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `files` | sounds |  | Required. |
| `loop` | true / false | `true` |  |
| `at` | number | `0` | From 0 to 86400 s. |
| `every` | number | `0` | 0 = play it once. From 0 to 86400 s. Only when `loop` is `false`. |
| `everyMax` | number | `0` | From 0 to 86400 s. Only when `loop` is `false`. |
| `speaker` | speaker | `"default"` |  |
| `volume` | number | `80` | From 0 to 100 %. |

#### `sound`: Play a sound

Plays a sound from the sounds folder on a speaker or this PC. With several sounds, a random one each time.
New keys get the icon `speaker` and the colour `#E67E22`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `files` | sounds |  | Several sounds: a random one each time. Required. |
| `mode` | choice | `"shot"` | One of `"shot"`, `"toggle"`, `"loop"`, `"hold"`, `"music"`, `"track"`. |
| `speaker` | speaker | `"default"` |  |
| `volume` | number | `80` | From 0 to 100 %. |
| `startAt` | number | `0` | Skip the beginning: start this far into the sound. Repeating sounds come back to this point, not to the beginning. From 0 to 86400 s. |
| `fade` | number | `0.3` | From 0 to 30 s. Only when `mode` is `"toggle"` or `"loop"` or `"hold"`. |

#### `stop-sounds`: Stop all sounds

Fades out everything that is playing, on every speaker.
New keys get the icon `stop` and the colour `#D93025`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `fade` | number | `0.8` | From 0 to 30 s. |

#### `timer`: Timer

Counts down on the key and can play a sound at zero. Press again to stop it, or to pause it and go on.
New keys get the icon `clock` and the colour `#E74C3C`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `minutes` | number | `5` | From 0 to 999. |
| `seconds` | number | `0` | From 0 to 59. |
| `pressAgain` | choice | `"reset"` | Paused: hold the key for a second to put it back to the start. One of `"reset"`, `"pause"`. |
| `end` | sounds | `[]` |  |
| `during` | sounds | `[]` | For example a ticking clock, or a recorded countdown. |
| `zeroAt` | number | `0` | For a recorded countdown: the second in the recording where it says zero. The timer lines it up. 0 = just repeat the sound. From 0 to 86400 s. |
| `speaker` | speaker | `"default"` |  |
| `volume` | number | `80` | From 0 to 100 %. |

#### `volume`: Speaker volume

Turns a speaker up or down, or sets it to a fixed volume.
New keys get the icon `volume-up` and the colour `#1ABC9C`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `change` | choice | `"up"` | One of `"up"`, `"down"`, `"set"`. |
| `amount` | number | `5` | From 0 to 100 %. |
| `speaker` | speaker | `"default"` |  |

### Deck

#### `brightness`: Brightness

Makes the deck's screens brighter or darker.
New keys get the icon `sun` and the colour `#F1C40F`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `change` | choice | `"up"` | One of `"up"`, `"down"`, `"set"`. |
| `amount` | number | `20` | From 1 to 100 %. |

#### `deck-off`: Turn the screens off

Makes the deck dark. The next key you press turns it on again.
New keys get the icon `moon` and the colour `#7F8C8D`. It can be a step in a list of steps.

No settings.

#### `folder`: Folder

Opens a set of keys of its own.
New keys get the icon `folder` and the colour `#5DADE2`.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `page` | folder |  | Required. |
| `show` | choice | `"icon"` | One of `"icon"`, `"inside"`. |

#### `label`: Just a picture or text

Does nothing when pressed. For headings and decoration.
New keys get the icon `text` and the colour `#7F8C8D`. It can go on the side display.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `text` | text | `""` |  |

#### `layout`: Switch layout

Puts another layout on the deck: another set of pages. Put one there too that goes back.
New keys get the icon `window` and the colour `#7F8C8D`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `layout` | layout |  | Required. |

#### `page`: Go to page

Shows another page of keys. Without a label, the key shows which.
New keys get the icon `arrow-right` and the colour `#7F8C8D`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `page` | page | `"next"` |  |

#### `page-name`: Name of the page

Shows which page the deck is on. Meant for the side display.
New keys get no icon and the colour `#7F8C8D`. It can go on the side display.

No settings.

### Macros

#### `cycle`: One after another

Does the first of these things on the first press, the second on the next, and so on, then starts again.
New keys get the icon `shuffle` and the colour `#8E44AD`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `steps` | steps |  | Required. |

#### `macro`: Macro

Does several things one after another. Press again while it runs to stop it.
New keys get the icon `list` and the colour `#8E44AD`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `steps` | steps |  | Required. |
| `times` | number | `1` | 0 = again and again, until you press the key once more. (As a step in something else: once.). From 0 to 9999 times. |

#### `presses`: Short, double and long press

One key for up to three things: a short press, two quick ones, or holding it for half a second.
New keys get the icon `switch` and the colour `#8E44AD`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `short` | steps | `[]` |  |
| `double` | steps | `[]` | With something here, a short press waits a moment to see whether a second one comes. |
| `long` | steps | `[]` |  |

#### `random`: One at random

Does one of these things, a different one each time if there are enough.
New keys get the icon `shuffle` and the colour `#8E44AD`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `steps` | steps |  | Required. |

#### `switch`: On/off switch

Does one thing on the first press and another on the second, and shows which is active.
New keys get the icon `switch` and the colour `#27AE60`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `on` | steps |  | Required. |
| `off` | steps | `[]` |  |

#### `wait`: Wait

A pause between two steps of a macro.
New keys get the icon `clock` and the colour `#7F8C8D`. Only works as a step in a list of steps, not as a key of its own.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `seconds` | number | `1` | From 0 to 3600 s. |

### Keyboard and PC

#### `close`: Close a program

Closes a program's windows, as with their X. It can still ask whether to save.
New keys get the icon `stop` and the colour `#C0392B`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `program` | text | `""` | Its file name, like "notepad.exe". Empty: the window in front. |

#### `command`: Run a command

Run a command, as in the Command Prompt.
New keys get the icon `terminal` and the colour `#7F8C8D`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `command` | text |  | Runs in cmd. A macro waits until it is done; use "start" to open something and go on. Required. |
| `show` | choice | `"nothing"` | Output: the first lines appear on the key (60 seconds at most). One of `"nothing"`, `"window"`, `"output"`. |

#### `hotkey`: Hotkey

Press a key or a key combination, like ctrl+shift+m.
New keys get the icon `keyboard` and the colour `#8E44AD`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `keys` | hotkey |  | Join keys with +, like ctrl+shift+m, win+d or f13. For the + key write plus. Required. |
| `hold` | true / false | `false` | Keep the keys down as long as the deck key is down, like push-to-talk. In a macro they are just tapped. |

#### `media`: Media button

Play, pause, skip or change the PC's volume.
New keys get the icon `music` and the colour `#27AE60`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `button` | choice | `"play-pause"` | Works like the media keys on a keyboard. One of `"play-pause"`, `"next"`, `"previous"`, `"stop"`, `"mute"`, `"volume-up"`, `"volume-down"`. |

#### `mouse`: Mouse

Click, drag, scroll or move the mouse.
New keys get the icon `burst` and the colour `#5D6D7E`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `what` | choice | `"click"` | To find the numbers for a place: choose the last one, put the mouse there and press the key. One of `"click"`, `"double"`, `"move"`, `"drag"`, `"scroll"`, `"scroll-side"`, `"place"`. |
| `button` | choice | `"left"` | One of `"left"`, `"right"`, `"middle"`, `"back"`, `"forward"`. Only when `what` is `"click"` or `"double"` or `"drag"`. |
| `where` | choice | `"here"` | One of `"here"`, `"at"`. Only when `what` is `"click"` or `"double"` or `"move"` or `"drag"`. |
| `x` | number | `0` | From -50000 to 50000 px. Only when `where` is `"at"`. |
| `y` | number | `0` | From -50000 to 50000 px. Only when `where` is `"at"`. |
| `toX` | number | `0` | From -50000 to 50000 px. Only when `what` is `"drag"`. |
| `toY` | number | `0` | From -50000 to 50000 px. Only when `what` is `"drag"`. |
| `notches` | number | `-3` | Below zero is down (or left), above zero is up (or right). From -100 to 100 notches of the wheel. Only when `what` is `"scroll"` or `"scroll-side"`. |

#### `open`: Open

Open a program, file, folder or web address.
New keys get the icon `window` and the colour `#2980B9`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `target` | path |  | A program, file or folder (%USERPROFILE% and the like work), a web address, or an app link like spotify:. Required. |
| `arguments` | text | `""` | Only for programs: what to pass to it when it starts. |

#### `pc-volume`: PC volume

Change or mute the volume of this PC, its microphone or one program. The key lights up while it's muted.
New keys get the icon `volume-up` and the colour `#27AE60`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `what` | choice | `"speakers"` | One of `"speakers"`, `"microphone"`, `"program"`. |
| `program` | text | `""` | Its file name, like "spotify.exe". It has to be playing something. Only when `what` is `"program"`. |
| `change` | choice | `"mute"` | One of `"mute"`, `"up"`, `"down"`, `"set"`. |
| `amount` | number | `10` | From 0 to 100 %. Only when `change` is `"up"` or `"down"` or `"set"`. |

#### `type`: Type text

Type a piece of text into the window in front.
New keys get the icon `text` and the colour `#5D6D7E`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `text` | text |  | Typed as it is, also emoji. A new line presses Enter. Required. |
| `enter` | true / false | `false` | Handy for sending a chat message. |

#### `web-request`: Web request

Send a request to a web address, for example to a smart home.
New keys get the icon `globe` and the colour `#16A085`. It can be a step in a list of steps.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `method` | choice | `"GET"` | GET asks for something; POST and PUT send something. One of `"GET"`, `"POST"`, `"PUT"`, `"DELETE"`. |
| `url` | text |  | Starts with http:// or https://. Required. |
| `headers` | text | `""` | One per line, like "Authorization: Bearer abc". |
| `body` | text | `""` | What to send, often JSON. |
| `show` | choice | `"nothing"` | Reply: a short answer appears on the key. One of `"nothing"`, `"reply"`. |

### Information

#### `clock`: Clock

Show the time and the date, here or somewhere else.
New keys get the icon `clock` and the colour `#5DADE2`. It can go on the side display.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `format` | choice | `"24"` | One of `"24"`, `"12"`. |
| `seconds` | true / false | `false` |  |
| `date` | true / false | `true` | For another place: the day of the week. |
| `place` | choice | `"here"` | One of `"here"`, `"Adelaide"`, `"Anchorage"`, `"Athens"`, `"Auckland"`, `"Bangkok"`, `"Beijing"`, `"Berlin"`, `"Brisbane"`, `"Buenos Aires"`, `"Cairo"`, `"Chicago"`, `"Denver"`, `"Dubai"`, `"Halifax"`, `"Helsinki"`, `"Hong Kong"`, `"Honolulu"`, `"Istanbul"`, `"Jakarta"`, `"Johannesburg"`, `"Karachi"`, `"Lagos"`, `"London"`, `"Los Angeles"`, `"Madrid"`, `"Manila"`, `"Melbourne"`, `"Mexico City"`, `"Moscow"`, `"Mumbai"`, `"Nairobi"`, `"New York"`, `"Paris"`, `"Perth"`, `"Phoenix"`, `"Sao Paulo"`, `"Seoul"`, `"Singapore"`, `"Sydney"`, `"Tokyo"`, `"Toronto"`, `"UTC"`, `"Vancouver"`. |

#### `stopwatch`: Stopwatch

Press to start, press again to pause. Hold it for a second to set it back to zero.
New keys get the icon `clock` and the colour `#E67E22`.

No settings.

#### `system`: PC load

Show how busy the processor and the memory are.
New keys get the icon `gauge` and the colour `#5DADE2`. It can go on the side display.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `what` | choice | `"both"` | CPU is the processor, RAM is the memory. One of `"cpu"`, `"memory"`, `"both"`. |

#### `weather`: Weather

Shows the weather somewhere. It comes from open-meteo.com, which gets to see the name of the place.
New keys get the icon `sun` and the colour `#F39C12`. It can go on the side display.

| Setting | Kind | Default | Notes |
|---|---|---|---|
| `place` | text |  | A town, like "Oslo". If there are several: with the country, like "Perth, Australia". Required. |
| `unit` | choice | `"celsius"` | One of `"celsius"`, `"fahrenheit"`. |

<!-- actions:end -->
