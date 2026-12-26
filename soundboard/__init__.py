"""Stream Dock Soundboard: sounds on HomePods, macros and plug-ins for a Stream Dock, without the maker's app."""
from pathlib import Path

__version__ = "1.2.0"
APP_ID = "streamdock-soundboard"

ROOT = Path(__file__).resolve().parent.parent
SOUNDS = ROOT / "sounds"
ICONS = ROOT / "icons"
LAYOUTS = ROOT / "layouts"
PLUGINS = ROOT / "plugins"
CACHE = ROOT / "cache"
LOGS = ROOT / "logs"

# Exit codes of the server that mean "starting it again won't help"
EXIT_CONFIG = 2
EXIT_PORT_IN_USE = 3


class UserError(Exception):
    """A problem the user can fix. Shown as one plain line, without a traceback."""
