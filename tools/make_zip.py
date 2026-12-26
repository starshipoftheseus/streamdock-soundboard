"""Make the two downloads of a release, in dist/:

Stream-Dock-Soundboard-<version>-portable.zip   ready to run, with its own Python and an exe
Stream-Dock-Soundboard-<version>-setup.zip      the source code; setup.cmd installs it with the Python on the PC

    .venv\\Scripts\\python.exe tools\\make_zip.py

Needs Windows and a Python from python.org (whose files go into the zip), and downloads the packages in
requirements.txt. Your own settings, sounds and layouts are left out, the same as with git."""
import compileall
import os
import py_compile
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from soundboard import __version__, library  # noqa: E402

NAME = "Stream Dock Soundboard"
DIST = ROOT / "dist"
SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", "cache", "logs", "layouts", "dist", "python"}
# for working on the program, or for running it with a Python of your own
FOR_DEVELOPERS = {".github", ".gitattributes", ".gitignore", "tests", "tools", "setup.cmd", "setup.ps1",
                  "requirements.txt", "requirements-dev.txt", "constraints.txt"}
# parts of Python that nothing here can use: other windows toolkits, tests, installers
NOT_IN_LIB = {"__pycache__", "site-packages", "test", "tests", "idlelib", "tkinter", "turtledemo", "turtle.py", "ensurepip",
              "venv", "lib2to3", "msilib", "pydoc_data"}
NOT_IN_DLLS = re.compile(r"(?i)^(_test.*|_ctypes_test.*|_tkinter.*|tcl.*|tk.*|zlib1.*|_msi.*|.*\.ico|.*\.cat)$")
NOT_IN_PACKAGES = re.compile(r"(?i)^(?!.*\.dist-info/)(.*/)?((tests?|bin|__pycache__|_pyinstaller|f2py|include)(/|$)|[^/]*\.(pyi|lib|h|c|a)$)"
                             r"|\.dist-info/(RECORD|INSTALLER|REQUESTED)$")
# DLLs every Windows 10 and 11 has. Anything else a file asks for has to be in the zip
WINDOWS_HAS = re.compile(r"(?i)^(api-ms-win-.*|kernel32|user32|gdi32|advapi32|shell32|shlwapi|ole32|oleaut32|ws2_32|crypt32|bcrypt|"
                         r"bcryptprimitives|ntdll|rpcrt4|version|winmm|iphlpapi|secur32|propsys|psapi|cfgmgr32|dbghelp|mscoree|ucrtbase|msvcrt)\.dll$")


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


def add_python(target):
    """The Python that runs this script, without what isn't needed. It only ever looks in the program's own folder."""
    base, version = Path(sys.base_prefix), "python{}{}".format(*sys.version_info)
    target.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", "python3.dll", f"{version}.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(base / name, target / name)
    for path in (base / "DLLs").iterdir():
        if not NOT_IN_DLLS.match(path.name):
            shutil.copy2(path, target / path.name)
    # the standard library as one file, already translated: starts faster than thousands of small ones
    work = target.parent / "lib"
    shutil.copytree(base / "Lib", work, ignore=lambda _folder, names: [n for n in names if n in NOT_IN_LIB])
    with zipfile.ZipFile(target / f"{version}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(work.rglob("*.py")):
            name = path.relative_to(work)
            compiled = path.with_suffix(".pyc")
            py_compile.compile(str(path), str(compiled), dfile=name.as_posix(), doraise=True, optimize=0,
                               invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
            z.write(compiled, name.with_suffix(".pyc"))
    shutil.rmtree(work)
    # with this file next to it, Python ignores PYTHONPATH, the registry and packages installed elsewhere on the PC
    (target / f"{version}._pth").write_text(f"{version}.zip\n.\npackages\n..\n", encoding="ascii")


def add_packages(target):
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--quiet", "--no-compile", "--only-binary", ":all:",
                    "--target", str(target), "-r", str(ROOT / "requirements.txt")], check=True)
    for path in sorted(target.rglob("*"), reverse=True):
        if path.is_file() and NOT_IN_PACKAGES.search(path.relative_to(target).as_posix()):
            path.unlink()
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    translate(target)


def translate(folder):
    """Python's translated files come along, so that it starts faster. A file that somebody changes is translated again."""
    if not compileall.compile_dir(folder, quiet=1, workers=0, stripdir=str(folder.parent),  # not where this PC keeps it
                                  invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH):
        sys.exit(f"Some files in {folder} aren't valid Python.")


def make_exe(target):
    compiler = Path(os.environ["SystemRoot"], "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe")
    about = target.parent / "about.cs"
    about.write_text("using System.Reflection;\n" + "".join(f'[assembly: {k}("{v}")]\n' for k, v in {
        "AssemblyTitle": NAME, "AssemblyProduct": NAME, "AssemblyDescription": "Sounds, macros and pages for a Stream Dock",
        "AssemblyCopyright": "MIT licence", "AssemblyVersion": f"{__version__}.0", "AssemblyFileVersion": f"{__version__}.0",
        "AssemblyInformationalVersion": __version__}.items()), encoding="utf-8")
    subprocess.run([str(compiler), "/nologo", "/target:winexe", "/platform:anycpu", "/optimize+", "/warnaserror+",
                    f"/win32icon:{ROOT / 'soundboard' / 'app.ico'}", f"/win32manifest:{ROOT / 'tools' / 'launcher.manifest'}",
                    "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", f"/out:{target}",
                    str(ROOT / "tools" / "launcher.cs"), str(about)], check=True)
    about.unlink()


def imported_dlls(path):
    """The DLLs an .exe, .dll or .pyd can't do without, from its import table."""
    data = path.read_bytes()

    def number(at, size=4):
        return int.from_bytes(data[at:at + size], "little")

    pe = number(0x3C)
    if data[:2] != b"MZ" or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError(f"{path.name} isn't a Windows program")
    optional, sections = pe + 24, number(pe + 6, 2)
    directory = optional + (112 if number(optional, 2) == 0x20B else 96)
    table = optional + number(pe + 20, 2)

    def offset(address):
        for i in range(sections):
            size, start, raw_size, raw = (number(table + 40 * i + 8 + 4 * n) for n in range(4))
            if start <= address < start + max(size, raw_size):
                return raw + address - start
        raise ValueError(f"{path.name}: damaged")

    if not number(directory + 8):
        return []
    names, at = [], offset(number(directory + 8))
    while number(at + 12):
        name = offset(number(at + 12))
        names.append(data[name:data.index(b"\0", name)].decode("ascii"))
        at += 20
    return names


def missing_dlls(folder):
    """What would be missing on a PC that has nothing but Windows."""
    files = [p for p in folder.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")]
    have = {p.name.lower() for p in files}
    return sorted({f"{path.name} needs {name}" for path in files for name in imported_dlls(path)
                   if name.lower() not in have and not WINDOWS_HAS.match(name)})


def without_licence(packages):
    """Licence texts that are missing: they have to go along with the packages."""
    missing = []
    for info in sorted(packages.glob("*.dist-info")):
        named = re.findall(r"(?m)^License-File: (.+?)\r?$", (info / "METADATA").read_text(encoding="utf-8").split("\n\n")[0])
        missing += [f"{info.name}: {name}" for name in named if not (info / name).is_file() and not (info / "licenses" / name).is_file()]
        if not named and not [p for p in info.rglob("*") if p.is_file() and re.match(r"(?i)(licen[cs]e|copying|notice)", p.name)]:
            missing.append(info.name)
    return missing


def with_our_paths(folder):
    """Files that tell where they were made, which can include somebody's name."""
    where = str(ROOT.parent).encode()
    return [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and where in p.read_bytes()]


def try_out(folder):
    """Run it once, as on a PC without Python."""
    env = {"SystemRoot": os.environ["SystemRoot"], "PATH": os.path.join(os.environ["SystemRoot"], "System32"), "TEMP": os.environ["TEMP"]}
    load = ("import sys, soundboard.server, soundboard.airplay, soundboard.mcp, miniaudio, numpy, PIL.ImageFont, PIL.WebPImagePlugin, pyatv.protocols.raop; "
            "assert all(p.startswith(sys.prefix) or p == sys.path[-1] for p in sys.path), sys.path")
    subprocess.run([str(folder / "python" / "python.exe"), "-c", load], env=env, cwd=folder, check=True)
    told = subprocess.run([os.path.join(env["PATH"], "cmd.exe"), "/c", str(folder / "soundboard.cmd"), "--version"], env=env, capture_output=True, text=True)
    if told.stdout.strip() != __version__:
        sys.exit(f"soundboard.cmd doesn't work: {told.stdout}{told.stderr}")


def build(folder):
    """Put the whole program together in `folder`."""
    for path in project_files():
        name = path.relative_to(ROOT)
        if name.parts[0] not in FOR_DEVELOPERS:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, folder / name)
    add_python(folder / "python")
    add_packages(folder / "python" / "packages")
    translate(folder / "soundboard")
    make_exe(folder / f"{NAME}.exe")


def pack(kind, files):
    """files: (where it is, its name in the zip)"""
    target = DIST / f"{NAME.replace(' ', '-')}-{__version__}-{kind}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, name in files:
            z.write(path, name)
    print(f"{target} ({target.stat().st_size / 1e6:.1f} MB, {len(files)} files)")


def main():
    work = DIST / "build"
    shutil.rmtree(work, ignore_errors=True)
    folder = work / NAME
    build(folder)
    if missing := missing_dlls(folder):
        sys.exit("These would be missing on a PC with only Windows:\n  " + "\n  ".join(missing))
    if bare := without_licence(folder / "python" / "packages"):
        sys.exit("No licence text for:\n  " + "\n  ".join(bare))
    if telling := with_our_paths(folder):
        sys.exit("With the path of this folder in them:\n  " + "\n  ".join(telling))
    try_out(folder)
    pack("portable", [(p, p.relative_to(work)) for p in sorted(folder.rglob("*")) if p.is_file()])
    pack("setup", [(p, Path("streamdock-soundboard") / p.relative_to(ROOT)) for p in project_files()])


if __name__ == "__main__":
    main()
