import json

import pytest

from conftest import TOKEN, make_config
from soundboard import UserError, config


def write(text, encoding="utf-8"):
    config.FILE.write_text(text, encoding=encoding)


def load_error():
    with pytest.raises(UserError) as e:
        config.load()
    return str(e.value)


def test_byte_order_mark_is_accepted():
    write(json.dumps({"token": TOKEN}), encoding="utf-8-sig")  # what Notepad and PowerShell 5 write
    assert config.load()["port"] == 8765


def test_missing_file_says_to_run_setup():
    assert "setup" in load_error()


def test_broken_json_names_the_line():
    write('{\n "port": 8765,\n "layout": oops\n}')
    assert "line 3" in load_error()


@pytest.mark.parametrize("changes, expected", [
    ({"port": "8765"}, "port"),
    ({"port": True}, "port"),
    ({"latencyMs": None}, "latencyMs"),
    ({"idleMinutes": "15"}, "idleMinutes"),
    ({"token": 12345678901234567}, "token"),
    ({"token": "short"}, "token"),
    ({"speakers": ["Kitchen"]}, "speakers"),
    ({"speakers": {"Kitchen": 40}}, "Kitchen"),
    ({"speakers": {"Kitchen": {"volume": "40"}}}, "Kitchen"),
    ({"speakers": {"Kitchen": {"volume": 150}}}, "Kitchen"),
    ({"speakers": {"local": {}}}, "local"),
    ({"defaultSpeaker": "Attic"}, "Attic"),
    ({"defaultSpeaker": ["Kitchen"]}, "defaultSpeaker"),
    ({"defaultSpeaker": "random"}, "no speakers"),
])
def test_bad_values_are_refused_readably(changes, expected):
    write(json.dumps({"token": TOKEN, **changes}))
    assert expected in load_error()


@pytest.mark.parametrize("top", ["[]", '"x"', "null"])
def test_top_level_must_be_an_object(top):
    write(top)
    assert "object" in load_error()


def test_non_ascii_speaker_names_survive_save_and_load():
    name = "Zoë’s Küche 寝室"
    config.save({"token": TOKEN, "defaultSpeaker": name, "speakers": {name: {"volume": 0}}})
    cfg = config.load()
    assert cfg["defaultSpeaker"] == name
    assert cfg["speakers"][name] == {"volume": 0, "mark": "Z"}  # volume 0 is not "unset"


def test_marks_are_short_or_arrows():
    cfg = make_config(speakers={"Kitchen": {"mark": "down"}, "Office": {"mark": "OFFICE"}})
    assert [s["mark"] for s in cfg["speakers"].values()] == ["down", "OF"]


def test_config_saved_as_ansi_is_a_readable_error():
    write('{"token": "%s", "speakers": {"Küche": {}}}' % TOKEN, encoding="cp1252")
    assert "UTF-8" in load_error()


def test_defaults_fill_in_everything_else():
    cfg = config.check({"token": TOKEN})
    assert cfg == {**config.DEFAULTS, "token": TOKEN}
    assert (cfg["defaultSpeaker"], cfg["layout"], cfg["brightness"], cfg["localVolume"]) == ("local", "example", 60, 100)


@pytest.mark.parametrize("name, low, high", [
    ("port", 1024, 65535), ("latencyMs", 250, 2000), ("idleMinutes", 0, 1440), ("brightness", 1, 100),
    ("deckOffMinutes", 0, 1440), ("localVolume", 0, 100),
])
def test_numbers_have_limits(name, low, high):
    for good in (low, high):
        assert config.check({"token": TOKEN, name: good})[name] == good
    for bad in (low - 1, high + 1):
        with pytest.raises(UserError, match=name):
            config.check({"token": TOKEN, name: bad})


def test_layout_must_be_a_name():
    with pytest.raises(UserError, match="layout"):
        config.check({"token": TOKEN, "layout": 3})


def test_speakers_take_the_general_latency_unless_they_have_their_own():
    cfg = config.check({"token": TOKEN, "latencyMs": 900, "speakers": {"A": {}, "B": {"latencyMs": 300}}})
    assert [s.get("latencyMs") for s in cfg["speakers"].values()] == [None, 300]
    assert cfg["speakers"]["A"]["volume"] == 40


def test_saving_replaces_the_file_in_one_step():
    config.save(make_config(brightness=33))
    assert config.load()["brightness"] == 33
    assert [p.name for p in config.FILE.parent.glob("config*")] == ["config.json"]


def test_tokens_are_long_and_different():
    first, second = config.new_token(), config.new_token()
    assert first != second and len(first) >= 32


def test_a_new_general_latency_reaches_speakers_that_never_had_their_own():
    cfg = config.check({"token": TOKEN, "speakers": {"Kitchen": {"volume": 40}}})
    changed = config.check({**cfg, "latencyMs": 1200})  # what Board.save_config and PUT /api/config do
    assert "latencyMs" not in changed["speakers"]["Kitchen"]  # so the player uses the general one
