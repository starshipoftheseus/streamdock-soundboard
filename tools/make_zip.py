"""Pack the project into dist/streamdock-soundboard-<version>.zip, for people who don't use git.

    .venv\\Scripts\\python.exe tools\\make_zip.py

Your own settings, sounds and layouts are left out, the same as with git."""
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from soundboard import __version__, library  # noqa: E402

SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", "cache", "logs", "layouts", "dist"}


def ours(parts):
    """False for what .gitignore keeps out."""
    if parts[-1] == "config.json" or parts[-1].endswith((".tmp", ".pyc")):
        return False
    if parts[0] == "sounds":
        return parts[1] == "README.txt" or "/".join(parts[1:]) in library.SHIPPED_SOUNDS
    if parts[0] == "icons":
        return len(parts) == 2 and parts[1].removesuffix(".png") in library.SHIPPED_ICONS
    return parts[0] != "plugins" or len(parts) == 2 or parts[1] == "dice"


def project_files():
    for folder, folders, files in os.walk(ROOT):
        folders[:] = sorted(f for f in folders if f not in SKIP)
        yield from (path for path in (Path(folder) / f for f in sorted(files)) if ours(path.relative_to(ROOT).parts))


def main():
    target = ROOT / "dist" / f"streamdock-soundboard-{__version__}.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in project_files():
            z.write(path, Path("streamdock-soundboard") / path.relative_to(ROOT))
    print(f"{target} ({target.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
