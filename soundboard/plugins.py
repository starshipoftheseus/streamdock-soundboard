"""Finds every action: the built-in ones in soundboard/actions/ and the plug-ins in plugins/<folder>/plugin.py."""
import importlib
import importlib.util
import inspect
import logging
import sys

from . import PLUGINS, UserError, actions
from .action import Action, valid_id

BUILT_IN = ("sound", "music", "deck", "pc", "info")
log = logging.getLogger("plugins")


def _found_in(module):
    """The finished actions made in this module (not the ones it imports, nor half-finished base classes)."""
    return [c for c in vars(module).values()  # in the order they are written, which is how the editor lists them
            if inspect.isclass(c) and issubclass(c, Action) and c.__module__ == module.__name__ and c.id and c.name]


def _load_plugin(folder):
    if not valid_id(folder.name):
        raise UserError("the folder name may only have small letters, digits, - and _.")
    name = f"soundboard_plugin_{folder.name.replace('-', '_')}"
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, folder / "plugin.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    found = _found_in(module)
    if not found:
        raise UserError("plugin.py has no actions in it: a class made from Action, with an id and a name.")
    for kind in found:
        if not valid_id(kind.id):
            raise UserError(f'the id "{kind.id}" may only have small letters, digits, - and _.')
        kind.id = f"{folder.name}.{kind.id}"
        kind.describe()  # finds mistakes in its fields now, not when somebody uses it
    return found


def load():
    """Returns ({id: action class}, [{"plugin", "message"}]). A broken plug-in never stops the others."""
    known, problems = {}, []
    for name in BUILT_IN:
        for kind in _found_in(importlib.import_module(f"{actions.__name__}.{name}")):
            known[kind.id] = kind
    for folder in sorted(PLUGINS.iterdir()) if PLUGINS.is_dir() else []:
        if not (folder / "plugin.py").is_file():
            continue
        try:
            known.update({kind.id: kind for kind in _load_plugin(folder)})
        except (Exception, SystemExit) as e:  # it's somebody else's code: anything can go wrong
            message = str(e) if isinstance(e, UserError) else f"{type(e).__name__}: {e}"
            log.warning("plug-in %s: %s", folder.name, message, exc_info=not isinstance(e, UserError))
            problems.append({"plugin": folder.name, "message": message})
    return known, problems
