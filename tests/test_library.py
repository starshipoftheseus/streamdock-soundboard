import asyncio
import os
from pathlib import Path

import pytest

from conftest import make_wav
from soundboard import UserError, library
from soundboard.mixer import ClipCache

AWKWARD = ["Café crème.wav", "Sam’s door.wav", "take #2.wav", "100% rain.wav", "Q&A.wav", "intro [live].wav",
           "  two  spaces .wav", "Ünïcode 雨/Überall ’n’ such.wav"]


@pytest.mark.parametrize("name", AWKWARD)
def test_awkward_names_are_listed_measured_and_decoded(sounds, name):
    make_wav(sounds / name, seconds=0.5)
    item = next(i for i in library.scan() if i["file"] == name)
    assert item["seconds"] == 0.5 and "error" not in item
    path = library.full_path(name)
    assert library.seconds(path) == pytest.approx(0.5)
    assert len(asyncio.run(ClipCache().get(path))) == 22050


def test_unreadable_file_is_listed_with_an_error(sounds):
    (sounds / "broken.wav").write_bytes(b"not audio")
    (sounds / "notes.txt").write_text("x")
    found = {i["file"]: i for i in library.scan()}
    assert set(found) == {"broken.wav", "ding.wav"}
    assert found["broken.wav"]["seconds"] is None and "broken.wav" in found["broken.wav"]["error"]


def test_missing_file_is_a_readable_error(sounds):
    with pytest.raises(UserError, match="gone.wav"):
        library.seconds(sounds / "gone.wav")


OUTSIDE = ["../x.wav", "..\\x.wav", "a/../../x.wav", "C:/x.wav", "/x.wav", "//server/share/x.wav",
           "\\\\server\\share\\x.wav", "\\\\?\\UNC\\server\\share\\x.wav"]


@pytest.fixture
def no_touching(monkeypatch):
    """Looking at //server/share at all makes Windows send the user's login to that server."""
    touched = []

    def trap(owner, name):
        real = getattr(owner, name)

        def check(path, *args, **kwargs):
            if str(path).endswith("x.wav"):
                touched.append((name, str(path)))
                raise AssertionError(f"{name} was called on {path}")
            return real(path, *args, **kwargs)
        monkeypatch.setattr(owner, name, check)

    for name in ("stat", "is_file", "exists", "resolve", "open"):
        trap(Path, name)
    for name in ("stat", "lstat"):
        trap(os, name)
    yield
    assert not touched


@pytest.mark.parametrize("file", OUTSIDE)
def test_paths_outside_sounds_are_refused_without_looking(no_touching, file):
    with pytest.raises(UserError, match="outside"):
        library.full_path(file)


def test_full_paths_inside_sounds_are_allowed(sounds):
    assert library.full_path(str(sounds / "ding.wav")) == library.full_path("ding.wav") == sounds / "ding.wav"


@pytest.mark.parametrize("rel, length, mode", [
    ("music/theme.mp3", 100, "music"), ("demo/my-soundtrack.ogg", 2, "music"), ("songs/a.mp3", 3, "music"),
    ("rain loop.wav", 3, "loop"), ("ambience/room.wav", 9, "loop"),
    ("door.wav", 1, "shot"), ("speech.wav", 8, "toggle"),
])
def test_guessed_mode(rel, length, mode):
    assert library.guess_mode(rel, length) == mode


def test_guessed_icon_and_name():
    assert library.guess_icon("03_heavy-rain.wav") == "rain"
    assert library.guess_icon("door.wav") == "speaker"  # there is no door icon in this folder
    assert library.display_name("demo/03_heavy-rain.wav") == "Heavy rain"


def test_icons_come_only_from_the_icons_folder(tmp_path):
    (tmp_path / "secret.png").write_bytes(b"x")
    assert library.icon_path("rain").name == "rain.png"
    for name in ("../secret", "..\\secret", str(tmp_path / "secret"), "nope", ""):
        assert library.icon_path(name) is None
    (library.ICONS / "photo.jpg").write_bytes(b"x")
    (library.ICONS / "notes.txt").write_text("x")
    assert library.icon_names() == ["photo", "rain", "speaker"]


def test_only_known_kinds_of_sound_are_listed_by_path(sounds):
    make_wav(sounds / "b" / "two.wav")
    make_wav(sounds / "A.WAV")
    (sounds / "half.wav.tmp").write_bytes(b"x")
    assert [(i["file"], i["folder"]) for i in library.scan()] == [("A.WAV", ""), ("b/two.wav", "b"), ("ding.wav", "")]
