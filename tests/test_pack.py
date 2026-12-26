"""Packs: making one, installing one, and everything a zip from the internet may contain."""
import io
import json
import os
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from conftest import key, make_wav, pages
from soundboard import ICONS, UserError, layout, library, pack, plugins
from soundboard import __main__ as cli


def wav(path):
    make_wav(path)
    data = path.read_bytes()
    path.unlink()
    return data


def picture(size=(64, 64), kind="PNG", color="red"):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, kind)
    return out.getvalue()


@pytest.fixture
def zipped(tmp_path):
    """zipped({"a/b.wav": b"...", ...}, name) makes a zip and returns its path."""
    def make(files, name="My pack.zip"):
        with zipfile.ZipFile(tmp_path / name, "w") as z:
            for file, content in files.items():
                z.writestr(file, json.dumps(content) if isinstance(content, dict) else content)
        return tmp_path / name
    return make


@pytest.fixture
def ding(tmp_path):
    return wav(tmp_path / "x.wav")


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def contents(file):
    with zipfile.ZipFile(file) as z:
        return {name: z.read(name) for name in z.namelist()}


# ---- there and back ---------------------------------------------------------------------------------------------
def test_a_layout_goes_to_somebody_else_with_everything_it_needs(tmp_path, sounds):
    make_wav(sounds / "doors" / "Creak ü.wav")
    make_wav(sounds / "demo" / "beep.wav")
    make_wav(sounds / "unused.wav")
    (library.ICONS / "Old").mkdir()
    for icon in ("own door", "Old/hatch"):
        (library.ICONS / f"{icon}.png").write_bytes(picture())
    data = pages(
        {"1": key("sound", "Door", files=["doors/Creak ü.wav", str(sounds / "ding.wav")], icon="own door"),
         "2": key("macro", steps=[{"action": "sound", "settings": {"files": "ding.wav", "speaker": "Kitchen"}}], icon="Old/hatch"),
         "3": key("scene", layers=[{"files": ["demo/beep.wav"], "speaker": ["Kitchen", "Office"]}], icon="rain")},
        side={"1": key("clock", icon="own door")})
    data["everyPage"] = {"15": key("timer", end="doors/Creak ü.wav", speaker="random")}
    for page in data["pages"]:
        for k in page["keys"].values():
            if icon := k["settings"].pop("icon", None):
                k["icon"] = icon
    data["side"]["1"] = {"action": "clock", "icon": "own door"}
    layout.save("Haunted", data)
    file = tmp_path / "Haunted.zip"
    done = pack.export("haunted", file)
    assert done == {"name": "Haunted", "layout": "Haunted", "sounds": ["ding.wav", "doors/Creak ü.wav"], "icons": ["Old/hatch", "own door"]}
    inside = contents(file)
    assert sorted(inside) == ["icons/Old/hatch.png", "icons/own door.png", "layouts/Haunted.json", "sounds/ding.wav", "sounds/doors/Creak ü.wav"]
    text = inside["layouts/Haunted.json"].decode()
    assert "Kitchen" not in text and "Office" not in text and str(tmp_path.name) not in text
    assert layout.load("Haunted") == data  # the original isn't touched

    # somebody else: nothing there but the demo sounds
    (sounds / "ding.wav").unlink()
    (sounds / "doors" / "Creak ü.wav").unlink()
    (library.ICONS / "own door.png").unlink()
    (library.ICONS / "Old" / "hatch.png").unlink()
    done = pack.install(file)
    assert done == {"name": "Haunted", "sounds": ["Haunted/ding.wav", "Haunted/doors/Creak ü.wav"], "leftOut": [],
                    "icons": ["Haunted/Old/hatch", "Haunted/own door"], "layouts": ["Haunted 2"], "unknownSpeakers": []}
    new = layout.load("Haunted 2")
    assert not layout.problems(new, plugins.load()[0], [])
    keys = new["pages"][0]["keys"]
    assert keys["1"]["settings"]["files"] == ["Haunted/doors/Creak ü.wav", "Haunted/ding.wav"] and keys["1"]["icon"] == "Haunted/own door"
    assert keys["2"]["settings"]["steps"][0]["settings"] == {"files": "Haunted/ding.wav", "speaker": "default"}
    assert keys["3"]["settings"]["layers"][0] == {"files": ["demo/beep.wav"], "speaker": ["default"]} and keys["3"]["icon"] == "rain"
    assert new["everyPage"]["15"]["settings"]["speaker"] == "random" and new["side"]["1"]["icon"] == "Haunted/own door"

    # and made into a pack again, the folders don't pile up
    again = pack.export("Haunted 2", tmp_path / "again.zip", "Haunted")
    assert again["sounds"] == ["ding.wav", "doors/Creak ü.wav"] and again["icons"] == ["Old/hatch", "own door"]


def test_text_that_looks_like_a_sound_is_left_alone(tmp_path, sounds):
    settings = {"text": "ding.wav"}
    layout.save("A", pages({"1": {"action": "type", "label": "ding.wav", "settings": settings}, "2": key("sound", files="gone.wav")}))
    assert pack.export("A", tmp_path / "A.zip")["sounds"] == []
    layout.save("B", pages({"1": {"action": "type", "label": "ding.wav", "settings": settings}, "2": key("sound", files="ding.wav")}))
    pack.export("B", tmp_path / "B.zip")
    pack.install(tmp_path / "B.zip")
    keys = layout.load("B 2")["pages"][0]["keys"]
    assert keys["1"] == {"action": "type", "label": "ding.wav", "settings": settings} and keys["2"]["settings"]["files"] == "B/ding.wav"


def test_two_files_with_the_same_place_in_the_pack_stay_apart(tmp_path, sounds):
    make_wav(sounds / "P" / "ding.wav", seconds=0.3)
    layout.save("P", pages({"1": key("sound", files=["ding.wav", "P/ding.wav"])}))
    done = pack.export("P", tmp_path / "P.zip")
    inside = contents(tmp_path / "P.zip")
    assert len(done["sounds"]) == 2 and inside["sounds/ding.wav"] != inside["sounds/ding 2.wav"]
    assert json.loads(inside["layouts/P.json"])["pages"][0]["keys"]["1"]["settings"]["files"] == ["ding.wav", "ding 2.wav"]
    layout.save("P", pages({"1": key("sound", files="P/ding.wav"), "2": key("sound", files="ding.wav")}))  # the other way round
    assert len(pack.export("P", tmp_path / "P.zip")["sounds"]) == 2


# ---- any zip ----------------------------------------------------------------------------------------------------
def test_a_zip_that_somebody_made_by_hand(zipped, ding, sounds):
    file = zipped({"Stuff/Bells/Big bell.wav": ding, "Stuff/arrow.left+2x.png": picture(), "Stuff/cover.jpg": picture((900, 500), "JPEG"),
                   "Stuff/LICENSE": "CC0", "Stuff/Read me!.txt": "hi", "__MACOSX/Stuff/._x.wav": b"", "Stuff/.DS_Store": b"", "Stuff/Thumbs.db": b""},
                  "Bell sounds (1).zip")
    done = pack.install(file)
    assert (done["name"], done["sounds"], done["icons"]) == ("Bell sounds", ["Bell sounds/Bells/Big bell.wav"], ["Bell sounds/arrow.left+2x", "Bell sounds/cover"])
    assert not done["leftOut"] and not done["layouts"]
    assert files(sounds / "Bell sounds") == ["Bells/Big bell.wav", "LICENSE.txt", "Read me!.txt"]
    assert library.icon_names()[-2:] == done["icons"] and Image.open(library.icon_path("Bell sounds/cover")).size == (384, 213)


def test_what_cant_be_used_is_left_out_and_said(zipped, ding, sounds, tmp_path):
    bad = {"noise.wav": b"not audio", "photo.png": b"not a picture", "run.exe": b"MZ", "plugin.py": "print()", "x/con.wav": ding,
           "a/../x.wav": ding, "notes.json": {"a": 1}, "deep.json": "[" * 100000, "odd.json": b"\xff\xfe{", "DING.wav": ding}
    done = pack.install(zipped({"ding.wav": ding, **bad}))
    assert done["sounds"] == ["My pack/ding.wav"] and not done["icons"] and not done["layouts"]
    assert {item["file"] for item in done["leftOut"]} == set(bad) and all(item["why"] for item in done["leftOut"])
    assert files(sounds) == ["My pack/ding.wav", "ding.wav"] and files(tmp_path / "cache") == []


@pytest.mark.parametrize("name", ["../evil.wav", "..\\evil.wav", "a/../../evil.wav", "/evil.wav", "C:/evil.wav", "C:\\evil.wav", "//server/share/evil.wav",
                                  "\\\\server\\share\\evil.wav", "evil.wav:stream.wav", "sounds/../../evil.wav", "...../evil.wav", "a/ /evil.wav"])
def test_nothing_gets_out_of_the_packs_own_folder(zipped, ding, sounds, tmp_path, name):
    before = files(tmp_path)
    file = zipped({"ok.wav": ding, name: ding, name.replace(".wav", ".png"): picture(), name.replace(".wav", ".json"): layout.empty()})
    pack.install(file, "P")
    new = set(files(tmp_path)) - set(before) - {"My pack.zip"}
    assert all(f.startswith(("sounds/P/", "icons/P/", "layouts/")) for f in new), new


@pytest.mark.parametrize("content", [b"", b"PK\x03\x04 broken", b"just text", picture()])
def test_files_that_are_no_zip(tmp_path, content):
    (tmp_path / "x.zip").write_bytes(content)
    with pytest.raises(UserError, match="isn't a zip"):
        pack.install(tmp_path / "x.zip")
    assert files(tmp_path / "cache") == []


def test_empty_locked_and_huge_ones(zipped, ding, monkeypatch, sounds):
    with pytest.raises(UserError, match="no sounds, pictures or layouts"):
        pack.install(zipped({"readme.txt": "x"}))
    locked = zipped({"a.wav": ding})
    data = bytearray(locked.read_bytes())
    data[data.index(b"PK\x01\x02") + 8] |= 1  # "encrypted"
    locked.write_bytes(data)
    with pytest.raises(UserError, match="password"):
        pack.install(locked)
    monkeypatch.setattr(pack, "MAX_BYTES", 1000)
    with pytest.raises(UserError, match="too big"):
        pack.install(zipped({"zeros.wav": bytes(5000)}))
    monkeypatch.setattr(pack, "MAX_FILES", 2)
    with pytest.raises(UserError, match="too big"):
        pack.install(zipped({f"{n}.txt": "" for n in range(3)}))
    assert files(sounds) == ["ding.wav"]


def test_a_damaged_file_inside_doesnt_stop_the_rest(zipped, ding, sounds):
    file = zipped({"a.wav": ding, "b.wav": ding + b"tail"})
    data = bytearray(file.read_bytes())
    data[data.index(b"tail")] ^= 255  # the checksum doesn't fit any more
    file.write_bytes(data)
    done = pack.install(file)
    assert done["sounds"] == ["My pack/a.wav"] and [item["file"] for item in done["leftOut"]] == ["b.wav"]


def test_speakers_you_dont_have_become_the_default_one(zipped):
    data = pages({"1": key("sound", files="demo/a.wav", speaker="Den"), "2": key("sound", files="demo/a.wav", speaker=["Kitchen", "Den", "Attic"]),
                  "3": key("sound", files="demo/a.wav", speaker="random")})
    done = pack.install(zipped({"L.json": data}), speakers=["Kitchen"])
    keys = layout.load("L")["pages"][0]["keys"]
    assert done["unknownSpeakers"] == ["Attic", "Den"]
    assert [keys[n]["settings"]["speaker"] for n in "123"] == ["default", ["Kitchen", "default"], "random"]


# ---- names and doing it again -----------------------------------------------------------------------------------
def test_installing_again_needs_a_yes_and_keeps_what_you_added(zipped, ding, sounds, tmp_path):
    pack.install(zipped({"a.wav": ding, "layouts/L.json": layout.empty()}))
    make_wav(sounds / "My pack" / "mine.wav")
    newer = zipped({"a.wav": ding + ding, "b.wav": ding, "layouts/L.json": layout.empty()})
    with pytest.raises(pack.Exists, match='already is a pack called "My pack"'):
        pack.install(newer)
    done = pack.install(newer, replace=True)
    assert done["layouts"] == ["L 2"] and files(sounds / "My pack") == ["a.wav", "b.wav", "mine.wav"]
    assert (sounds / "My pack" / "a.wav").read_bytes() == ding + ding


@pytest.mark.parametrize("name", ["", " ", "demo", "Demo", "a/b", "..", "a.b", "con", " x", "x" * 51, 5, "a\nb", "<b>"])
def test_names_a_pack_cant_have(zipped, ding, name, sounds):
    with pytest.raises(UserError, match="can't be the name of a pack"):
        pack.install(zipped({"a.wav": ding}), name)
    assert files(sounds) == ["ding.wav"]


@pytest.mark.parametrize("file, name", [("Haunted v1.2.zip", "Haunted v1-2"), ("x (2).ZIP", "x"), ("D:/Downloads/überall.zip", "überall"),
                                        ("???.zip", "Pack"), ("a" * 80 + ".zip", "a" * 50)])
def test_the_name_comes_from_the_file(file, name):
    assert pack.name_from(file) == name and pack.check_name(name)


def test_layout_names_from_a_pack_are_made_to_fit(zipped):
    done = pack.install(zipped({"layouts/Größe & Co!.json": layout.empty(), "layouts/!!.json": layout.empty()}))
    assert done["layouts"] == ["Grosse Co", "Layout"] and set(done["layouts"]) <= set(layout.names())


# ---- the command line -------------------------------------------------------------------------------------------
def test_on_the_command_line(tmp_path, sounds, capsys, monkeypatch):
    from soundboard import config
    config.save({"token": "x" * 20, "layout": "Mine"})
    layout.save("Mine", pages({"1": key("sound", files="ding.wav")}))
    monkeypatch.chdir(tmp_path)
    assert cli.main(["export-pack"]) == 0 and (tmp_path / "Mine.zip").is_file()
    assert "allowed to share" in capsys.readouterr().out
    assert cli.main(["export-pack"]) == 2 and cli.main(["export-pack", "--replace"]) == 0
    assert cli.main(["import-pack", "Mine.zip", "--json"]) == 0
    capsys.readouterr()
    assert cli.main(["import-pack", "Mine.zip"]) == 2 and "--replace" in capsys.readouterr().err
    assert cli.main(["import-pack", "Mine.zip", "--name", "Other"]) == 0
    out = capsys.readouterr().out
    assert "Installed Other: 1 sound, 0 icons, 1 layout." in out and "It has no commands" in out
    assert cli.main(["import-pack", "nothing.zip"]) == 2


def test_the_list_of_icons_that_come_with_the_program():
    assert {p.stem for p in ICONS.glob("*.png")} >= library.SHIPPED_ICONS


# ---- names from other computers -----------------------------------------------------------------------------------
class OldName(zipfile.ZipInfo):
    """A name written without saying that it is Unicode."""

    def _encodeFilenameFlags(self):
        return self.raw, 0


def old_zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for n, (raw, content) in enumerate(files):
            item = OldName(f"file{n}")
            item.raw = raw
            z.writestr(item, content)
    return path


@pytest.mark.parametrize("coded", [lambda name: name.encode("utf-8"), lambda name: name.encode("oem"),
                                   lambda name: unicodedata.normalize("NFD", name).encode("utf-8")], ids=["utf-8", "old windows", "mac"])
def test_names_with_accents_from_any_program(tmp_path, sounds, ding, coded):
    data = pages({"1": {**key("sound", files="Türen/Café.wav"), "icon": "Tür"}})
    file = old_zip(tmp_path / "Zoë.zip", [(coded("sounds/Türen/Café.wav"), ding), (coded("icons/Tür.png"), picture()),
                                          (b"layouts/L.json", json.dumps(data))])
    done = pack.install(file)
    assert (done["name"], done["sounds"], done["icons"], done["leftOut"]) == ("Zoë", ["Zoë/Türen/Café.wav"], ["Zoë/Tür"], [])
    assert not layout.problems(layout.load("L"), plugins.load()[0], [])


def test_icons_keep_names_with_signs_in_them(tmp_path):
    for name in ("dragon (1)", "door.v2"):
        (library.ICONS / f"{name}.png").write_bytes(picture())
    layout.save("L", pages({"1": {"action": "label", "icon": "dragon (1)"}, "2": {"action": "label", "icon": "door.v2"}}))
    pack.export("L", tmp_path / "Signs.zip")
    assert pack.install(tmp_path / "Signs.zip")["icons"] == ["Signs/door.v2", "Signs/dragon (1)"]
    keys = layout.load("L 2")["pages"][0]["keys"]
    assert [keys[n]["icon"] for n in "12"] == ["Signs/dragon (1)", "Signs/door.v2"]
    assert not layout.problems(layout.load("L 2"), plugins.load()[0], [])


def test_names_that_only_other_computers_allow(zipped, ding, sounds):
    data = pages({"1": {**key("sound", files=["Who?.wav", "a: b/x.wav"]), "icon": "<3"}})
    done = pack.install(zipped({"sounds/Who?.wav": ding, "sounds/a: b/x.wav": ding, "icons/<3.png": picture(), "L.json": data}, "Mac.zip"))
    assert (done["sounds"], done["icons"], done["leftOut"]) == (["Mac/Who-.wav", "Mac/a- b/x.wav"], ["Mac/-3"], [])
    assert not layout.problems(layout.load("L"), plugins.load()[0], [])


def test_long_names_go_there_and_back(tmp_path, sounds):
    long = "/".join(["a" * 40] * 2 + ["b" * 20 + ".wav"])
    make_wav(sounds / long)
    name = "Long " * 11  # 55 letters, more than a pack may have
    layout.save(name.strip(), pages({"1": key("sound", files=long)}))
    pack.export(name.strip(), tmp_path / "L.zip")
    library.SOUNDS.joinpath(long).unlink()
    done = pack.install(tmp_path / "L.zip")
    assert done["sounds"] == [f"L/{long}"] or [item["why"] for item in done["leftOut"]] == ["its name can't be used on this PC"]  # where the test runs decides
    layout.save("demo", layout.empty())
    assert pack.export("demo", tmp_path / "d.zip")["name"] == "demo pack" and pack.name_from("demo.zip") == "demo pack"


def test_an_own_sound_in_the_demo_folder_is_taken_along(tmp_path, sounds):
    for name in ("beep", "mine"):
        make_wav(sounds / "demo" / f"{name}.wav")
    layout.save("L", pages({"1": key("sound", files=["demo/beep.wav", "demo/mine.wav"])}))
    assert pack.export("L", tmp_path / "L.zip")["sounds"] == ["demo/mine.wav"]


def test_old_files_can_be_packed(tmp_path, sounds):
    os.utime(sounds / "ding.wav", (0, 0))
    layout.save("L", pages({"1": key("sound", files="ding.wav")}))
    assert pack.export("L", tmp_path / "L.zip")["sounds"] == ["ding.wav"] and not list(tmp_path.glob("*.tmp"))


# ---- all or nothing -----------------------------------------------------------------------------------------------
def test_a_pack_that_fails_leaves_nothing_behind(zipped, ding, sounds, tmp_path):
    before = files(tmp_path)
    file = zipped({"a.wav": ding, "x.wav": ding, "x.wav/y.wav": ding, "p.png": picture(), "L.json": layout.empty()})
    for _again in range(2):  # the second time it doesn't say that the pack is there already
        with pytest.raises(UserError, match="couldn't be installed|There is a folder"):
            pack.install(file, "P")
        assert files(tmp_path) == sorted([*before, "My pack.zip"]) and not (sounds / "P").exists() and not (library.ICONS / "P").exists()


def test_a_failed_replacement_puts_the_old_files_back(zipped, ding, sounds, tmp_path, monkeypatch):
    pack.install(zipped({"a.wav": ding, "p.png": picture()}), "P")
    make_wav(sounds / "P" / "my own.wav")
    before = {f: (tmp_path / f).read_bytes() for f in files(tmp_path)}
    newer = zipped({"a.wav": wav(make_wav(tmp_path / "n.wav", seconds=0.4)), "b.wav": ding, "p.png": picture(color="blue"), "L.json": layout.empty()}, "n.zip")

    def full(*_args):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(layout, "save", full)
    with pytest.raises(UserError, match="No space left"):
        pack.install(newer, "P", replace=True)
    newer.unlink()
    assert {f: (tmp_path / f).read_bytes() for f in files(tmp_path)} == before


def test_damage_in_one_file_only_costs_that_file(tmp_path, sounds, ding):
    file = tmp_path / "D.zip"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("good.wav", ding)
        z.writestr("bad.wav", ding)
    with zipfile.ZipFile(file) as z:
        start = z.getinfo("bad.wav").header_offset + 30 + len("bad.wav")
    data = bytearray(file.read_bytes())
    data[start:start + 6] = b"\xff" * 6
    file.write_bytes(data)
    done = pack.install(file)
    assert done["sounds"] == ["D/good.wav"] and [item["file"] for item in done["leftOut"]] == ["bad.wav"]


@pytest.mark.parametrize("what", ["name", "version"])
def test_a_damaged_list_of_contents(zipped, ding, sounds, what):
    file = zipped({"Tür.wav": ding})
    data = bytearray(file.read_bytes())
    start = data.rindex(b"PK\x01\x02")
    data[start + 46 + 1 if what == "name" else start + 6] = 0xFF
    file.write_bytes(data)
    with pytest.raises(UserError, match="damaged"):
        pack.install(file)
    assert files(sounds) == ["ding.wav"]


@pytest.mark.parametrize("label", ["\\ud800", None], ids=["half a character", "too deep"])
def test_layouts_that_cant_be_saved_are_left_out(zipped, ding, label):
    text = json.dumps(pages({"1": {"action": "label", "label": "LABEL", "settings": {"x": "DEEP"}}}))
    text = text.replace("LABEL", label) if label else text.replace('"DEEP"', "[" * 900 + "]" * 900)
    done = pack.install(zipped({"a.wav": ding, "L.json": text}))
    assert done["sounds"] == ["My pack/a.wav"] and not done["layouts"] and len(done["leftOut"]) == 1 and not list(layout.LAYOUTS.glob("*"))


def test_packs_at_the_same_time_dont_take_each_others_names(zipped):
    zips = [zipped({"Same.json": layout.empty(), f"{n}.png": picture()}, f"Pack {n}.zip") for n in range(6)]
    with ThreadPoolExecutor(6) as pool:
        got = [done["layouts"][0] for done in pool.map(pack.install, zips)]
    assert sorted(got) == layout.names() and len(set(got)) == 6


# ---- what a layout does -------------------------------------------------------------------------------------------
def test_importing_says_what_the_keys_do_to_the_pc(zipped, capsys, monkeypatch):
    from soundboard import config
    config.save({"token": "x" * 20, "layout": "L"})
    steps = [{"action": "command", "settings": {"command": "calc.exe"}}]
    data = pages({"1": key("macro", steps=[{"action": "switch", "settings": {"on": steps, "off": []}}]), "2": key("sound", files="ding.wav")})
    file = zipped({"L.json": {**data, "everyPage": {"3": key("web-request", url="http://a.example/x"), "4": key("nope.thing", x=5)}}})
    assert cli.main(["import-pack", str(file)]) == 0
    out = capsys.readouterr().out
    for line in ("Main, key 1: runs a command: calc.exe", "Every page, key 3: contacts: http://a.example/x", "Every page, key 4: uses the plug-in action nope.thing: 5"):
        assert line in out
    assert "key 2" not in out
    assert cli.main(["show", "L"]) == 0 and "Main, key 1: runs a command: calc.exe" in capsys.readouterr().out


def test_pictures_that_move_keep_moving(zipped):
    out = io.BytesIO()
    Image.new("RGB", (40, 40), "red").save(out, "GIF", save_all=True, append_images=[Image.new("RGB", (40, 40), "blue")], duration=100)
    pack.install(zipped({"party.png": picture()}), "Fun")
    done = pack.install(zipped({"party.gif": out.getvalue()}), "Fun", replace=True)
    assert done["icons"] == ["Fun/party"] and files(library.ICONS / "Fun") == ["party.gif"]  # the .png made way for it
    layout.save("L", pages({"1": {"action": "label", "icon": "Fun/party"}}))
    pack.export("L", library.ICONS.parent / "out.zip")
    assert "icons/Fun/party.gif" in contents(library.ICONS.parent / "out.zip")


def test_keys_that_switch_layouts_find_the_new_names(zipped):
    layout.save("B", pages({}))  # yours, which has nothing to do with it
    to = lambda name: pages({"1": key("layout", layout=name)})  # noqa: E731
    done = pack.install(zipped({"layouts/A.json": to("b"), "layouts/B.json": to("A")}))
    assert done["layouts"] == ["A", "B 2"]
    assert [layout.load(n)["pages"][0]["keys"]["1"]["settings"]["layout"] for n in done["layouts"]] == ["B 2", "A"]


def test_a_damaged_moving_picture_is_left_out(zipped, ding):
    out = io.BytesIO()
    frames = [Image.new("RGB", (40, 40), (n * 20, 9, 9)) for n in range(10)]
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=100)
    done = pack.install(zipped({"a.wav": ding, "bad.gif": out.getvalue()[:30]}))
    assert done["sounds"] and not done["icons"] and done["leftOut"][0]["file"] == "bad.gif"
