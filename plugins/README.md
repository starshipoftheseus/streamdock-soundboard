# Plug-ins

Plug-ins add new kinds of keys. Each plug-in is a folder in this directory containing a `plugin.py` file.

| Plug-in | Description |
|---|---|
| `dice/` | Rolls dice: totals such as d20 or 3d6+2, 2d12 with Hope and Fear, or pools that count successes. It also serves as the reference example for writing your own. |

## Installing a plug-in

Copy the plug-in's folder into this directory, then run `soundboard restart` or click the button for reloading
plug-ins in the editor. To write your own, see the [plug-in development guide](../docs/PLUGINS.md).

> **Warning:** A plug-in is a program and can do anything on your PC that you can. Only install plug-ins from people
> you trust, and review the code if you can.

Plug-ins written for the manufacturer's Stream Dock app or for Elgato Stream Deck are not compatible.
