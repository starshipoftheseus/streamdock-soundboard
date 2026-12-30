"""Layout files and the settings of actions: what is accepted, what is refused and what people are told."""
import json
import math

import pytest

from conftest import make_wav, pages, key
from soundboard import UserError, layout, library, plugins
from soundboard.action import Action, Context, Field, clean

SPEAKERS = ["Kitchen", "Office"]


@pytest.fixture
def context(sounds):
    return Context(plugins.load()[0], SPEAKERS, ["Main", "Two"])


def field(type, **kw):
    return Field("x", type, "Thing", **kw)


GOOD = [
    (field("text"), "hi", "hi"), (field("text"), 5, "5"), (field("text"), 1.5, "1.5"), (field("text"), None, ""),
    (field("path"), '  "C:\\a b\\x.exe" ', "C:\\a b\\x.exe"),
    (field("number", min=0, max=10), 0, 0), (field("number", min=0, max=10), 10, 10), (field("number", min=3), None, 3),
    (field("bool"), True, True), (field("bool"), None, False),
    (field("choice", options=["a", "b"]), "b", "b"), (field("choice", options=["a", "b"]), None, "a"),
    (field("hotkey"), "ctrl+shift+m", "ctrl+shift+m"), (field("hotkey"), "", ""),
    (field("sounds"), "ding.wav", ["ding.wav"]), (field("sounds"), ["ding.wav", "a/B.WAV"], ["ding.wav", "a/B.WAV"]),
    (field("sounds"), [], []),
    (field("speaker"), None, "default"), (field("speaker"), "Office", "Office"), (field("speaker"), "local", "local"),
    (field("speaker"), "random", "random"), (field("speaker"), "all", "all"),
    (field("speaker"), ["Kitchen", "local"], ["Kitchen", "local"]),
    (field("page"), None, "next"), (field("page"), "previous", "previous"), (field("page"), "back", "back"),
    (field("page"), "Two", "Two"),
    (field("steps"), [{"action": "wait"}], [{"action": "wait", "settings": {"seconds": 1}}]),
    (field("list", fields=[Field("n", "number", "N", 2)]), [{}, {"n": 3}], [{"n": 2}, {"n": 3}]),
]


@pytest.mark.parametrize("spec, value, result", GOOD, ids=lambda v: getattr(v, "type", None))
def test_good_values(context, sounds, spec, value, result):
    make_wav(sounds / "a" / "B.WAV")
    assert spec.clean(value, context) == result


BAD = [
    (field("text"), True, "must be text"), (field("text"), ["a"], "must be text"), (field("text"), {}, "must be text"),
    (field("text", required=True), "", "empty"), (field("path", required=True), '  "" ', "empty"),
    (field("number"), "5", "must be a number"), (field("number"), True, "must be a number"),
    (field("number"), math.nan, "must be a number"), (field("number", min=1, max=9), 0, "from 1 to 9"),
    (field("number", min=1, max=9), 10, "from 1 to 9"), (field("number", min=1), 0, "at least 1"),
    (field("number", max=9), 10, "at most 9"), (field("number", max=9), math.inf, "at most 9"),
    (field("bool"), 1, "true or false"), (field("bool"), "yes", "true or false"),
    (field("choice", options=["a", "b"]), "c", 'can\'t be "c"'), (field("choice", options=["a"]), ["a"], "can't be"),
    (field("hotkey"), "ctrl+nothing", "nothing"), (field("hotkey"), 5, "keys"),
    (field("sounds"), "gone.wav", "no sounds/gone.wav"), (field("sounds"), "ding.exe", "supported"),
    (field("sounds"), "../ding.wav", "outside"), (field("sounds"), [""], "list of sounds"),
    (field("sounds"), [1], "list of sounds"), (field("sounds"), 5, "list of sounds"),
    (field("sounds", required=True), [], "empty"),
    (field("speaker"), "Attic", "Attic"), (field("speaker"), ["Kitchen", "Attic"], "Attic"),
    (field("speaker"), [], "empty"), (field("speaker"), 3, "no speaker"), (field("speaker"), {"a": 1}, "no speaker"),
    (field("page"), "Nowhere", "Nowhere"), (field("page"), 2, "no page"),
    (field("steps"), "wait", "list of steps"), (field("steps"), ["wait"], "step 1"),
    (field("steps"), [{"action": "nope"}], 'step 1: there is no action "nope"'),
    (field("steps"), [{"action": "wait"}, {"action": "label"}], "step 2"),  # can't be a step
    (field("steps"), [{"action": "wait", "settings": "1"}], "must be an object"),
    (field("steps", required=True), [], "empty"),
    (field("list", fields=[]), "x", "list of objects"), (field("list", fields=[]), [1], "list of objects"),
    (field("list", fields=[Field("n", "number", "N")]), [{}, {"n": "x"}], "Thing 2: N must be a number"),
    (field("list", fields=[], required=True), [], "empty"),
]


@pytest.mark.parametrize("spec, value, says", BAD, ids=lambda v: getattr(v, "type", None))
def test_bad_values_are_refused_readably(context, spec, value, says):
    with pytest.raises(UserError) as e:
        spec.clean(value, context)
    assert says in str(e.value)


def test_unknown_field_type_is_a_programmer_error():
    with pytest.raises(ValueError):
        Field("x", "colour", "X")


def test_unknown_setting_names_what_there_is(context):
    with pytest.raises(UserError, match='unknown setting "volum".*files, mode, speaker, volume, startAt, fade'):
        context.check({"action": "sound", "settings": {"files": "ding.wav", "volum": 3}})


def test_settings_that_are_not_in_use_are_replaced_by_the_default(context):
    """`only`: a "fade" left over from another mode is neither checked nor used."""
    _kind, settings = context.check({"action": "sound", "settings": {"files": "ding.wav", "mode": "shot", "fade": "junk"}})
    assert settings["fade"] == 0.3
    with pytest.raises(UserError, match="Fade out"):
        context.check({"action": "sound", "settings": {"files": "ding.wav", "mode": "loop", "fade": "junk"}})
    spec = [Field("loop", "bool", "Loop", True), Field("every", "number", "Every", 0, only={"loop": [False]})]
    assert clean(spec, {"every": 9}, context) == {"loop": True, "every": 0}
    assert clean(spec, {"loop": False, "every": 9}, context) == {"loop": False, "every": 9}


def nested(levels):
    step = {"action": "wait"}
    for _ in range(levels - 1):
        step = {"action": "macro", "settings": {"steps": [step]}}
    return step


def test_steps_inside_steps_have_a_limit(context):
    context.check(nested(5))
    with pytest.raises(UserError, match="too many steps inside steps"):
        context.check(nested(6))
    context.check(nested(5))  # the depth is counted down again after a failure


def test_describe_lists_every_field_for_the_editor_and_for_ai():
    actions, problems = plugins.load()
    assert not problems
    described = {k: a.describe() for k, a in actions.items()}
    json.dumps(described)
    assert described["sound"]["fields"][0] == {"name": "files", "type": "sounds", "label": "Sound", "default": [],
                                                "help": "Several sounds: a random one each time", "required": True}
    assert described["scene"]["fields"][0]["fields"][3]["only"] == {"loop": [False]}
    assert described["wait"]["alone"] is False and described["label"]["step"] is False and described["clock"]["side"]


def test_check_is_called_with_the_complete_settings(context):
    with pytest.raises(UserError, match="at least one second"):
        context.check({"action": "timer", "settings": {"minutes": 0}})


# ---- layout files --------------------------------------------------------------------------------------------------
BROKEN = [
    ([], "at least one page"), ({}, "at least one page"), ({"pages": []}, "at least one page"),
    ({"pages": [{"name": "Main"}], "extra": 1}, "extra"),
    ({"pages": ["Main"]}, "Page 1"), ({"pages": [{"name": " "}]}, "Page 1"), ({"pages": [{"name": "x" * 41}]}, "40"),
    ({"pages": [{"name": "A"}, {"name": 2}]}, "Page 2"),
    ({"pages": [{"name": "next"}]}, "next"), ({"pages": [{"name": "back"}]}, "back"),
    ({"pages": [{"name": "A"}, {"name": "A"}]}, 'two pages called "A"'),
    ({"pages": [{"name": "A", "key": {}}]}, 'A: unknown "key"'),
    ({"pages": [{"name": "A", "apps": "x.exe"}]}, "A: \"apps\""), ({"pages": [{"name": "A", "apps": [" "]}]}, "apps"),
    ({"pages": [{"name": "A", "keys": []}]}, "A: \"keys\""),
    ({"pages": [{"name": "A", "keys": {"16": {"action": "label"}}}]}, 'A: there is no key "16"'),
    ({"pages": [{"name": "A", "keys": {"0": {"action": "label"}}}]}, 'no key "0"'),
    ({"pages": [{"name": "A", "keys": {"3": "label"}}]}, "A, key 3"),
    ({"pages": [{"name": "A", "keys": {"3": {}}}]}, "A, key 3"),
    ({"pages": [{"name": "A", "keys": {"3": {"action": 5}}}]}, "A, key 3"),
    ({"pages": [{"name": "A", "keys": {"3": {"action": "sound", "files": []}}}]}, 'A, key 3: unknown "files"'),
    ({"pages": [{"name": "A"}], "side": {"4": {"action": "clock"}}}, 'Side display: there is no key "4"'),
    ({"pages": [{"name": "A"}], "everyPage": {"16": {"action": "clock"}}}, 'Every page: there is no key "16"'),
    ({"pages": [{"name": "A"}], "everyPage": []}, "Every page"),
    ({"pages": [{"name": "A", "folder": True}]}, "must not be a folder"),
    ({"pages": [{"name": "A"}, {"name": "B", "folder": "yes"}]}, "true or false"),
    ({"pages": [{"name": "*"}]}, "meaning of its own"), ({"pages": [{"name": "A\nB"}]}, "line breaks"),
]


@pytest.mark.parametrize("data, says", BROKEN)
def test_a_broken_layout_is_refused_and_says_where(data, says):
    with pytest.raises(UserError) as e:
        layout.check(data)
    assert says in str(e.value)
    with pytest.raises(UserError):
        layout.save("test", data)
    assert not list(layout.LAYOUTS.iterdir())


def test_problems_name_the_page_and_key(context):
    data = pages({"1": key("sound", "Rain", files=["gone.wav"]), "2": key("label")},
                 {"7": {"action": "nope"}}, side={"2": key("sound", files=["ding.wav"])})
    found = layout.problems(data, context.actions, SPEAKERS)
    assert [(p["page"], p["key"], p["label"]) for p in found] == [("Main", "1", "Rain"), ("Two", "7", ""), (None, "2", "")]
    assert "no sounds/gone.wav" in found[0]["message"] and '"nope"' in found[1]["message"]
    assert "side display" in found[2]["message"]


@pytest.mark.parametrize("extra, says", [
    ({"label": 5}, '"label" must be text'), ({"icon": ["a"]}, '"icon" must be text'),
    ({"color": "red"}, "#3498DB"), ({"color": "#12345"}, "#3498DB"), ({"icon": "nope"}, 'no icon called "nope"'),
    ({"icon": "../config"}, "no icon"),
])
def test_looks_of_a_key_are_checked(context, extra, says):
    with pytest.raises(UserError) as e:
        layout.check_key({"action": "label", **extra}, context)
    assert says in str(e.value)


def test_good_looks_are_accepted(context):
    layout.check_key({"action": "label", "label": "A", "icon": "", "color": "#aBc123"}, context, side=True)
    layout.check_key({"action": "label", "icon": "rain", "color": None, "label": None}, context)


def test_save_and_load_keep_non_english_text(tmp_path):
    data = pages({"1": key("label", "Küche 寝室 ☕")})
    layout.save("My layout_2-a", data)
    assert layout.load("My layout_2-a") == data
    assert "寝室" in (layout.LAYOUTS / "My layout_2-a.json").read_text(encoding="utf-8")
    assert layout.names() == ["My layout_2-a"]
    assert not list(layout.LAYOUTS.glob("*.tmp"))


@pytest.mark.parametrize("content, says", [
    (b'{"pages": [', "line 1"), ('{"pages": [{"name": "Küche"}]}'.encode("cp1252"), "UTF-8"),
])
def test_unreadable_files_are_readable_errors(content, says):
    (layout.LAYOUTS / "x.json").write_bytes(content)
    with pytest.raises(UserError, match=says):
        layout.load("x")


def test_a_byte_order_mark_is_accepted():
    (layout.LAYOUTS / "x.json").write_text(json.dumps(layout.empty()), encoding="utf-8-sig")
    assert layout.load("x") == layout.empty()


@pytest.mark.parametrize("name", ["..", "../x", "a/b", "a\\b", "", " x", "x.json", "x" * 61, None, 5])
def test_names_that_could_leave_the_folder_are_refused(name):
    with pytest.raises(UserError, match="layout name"):
        layout.path_for(name)


def test_a_missing_layout_lists_the_others():
    layout.save("one", layout.empty())
    with pytest.raises(UserError, match="Yours: one"):
        layout.load("two")


def test_names_skip_files_that_are_not_layouts():
    for file in ("b.json", "A.json", "_hidden.json", "c.txt"):
        (layout.LAYOUTS / file).write_text("{}")
    assert layout.names() == ["A", "b"]


def test_a_step_whose_action_is_not_text_is_a_readable_problem(context):
    data = pages({"1": key("macro", steps=[{"action": ["sound"]}])})
    assert layout.problems(data, context.actions, SPEAKERS)


class Fussy(Action):
    id, name = "fussy", "Fussy"

    @classmethod
    def check(cls, settings):
        raise ValueError("oops")


def test_a_plugin_that_fails_in_check_is_a_problem_not_a_crash():
    assert layout.problems(pages({"1": key("fussy")}), {"fussy": Fussy}, [])


# ---- keys on every page, and folders -------------------------------------------------------------------------------------
def to(target):
    return key("page", page=target)


def shown(own, every=None, is_folder=True):
    """What is on a page, as {position: (where it's from, the page it goes to or its action)}."""
    page = {"name": "P", "folder": is_folder, "keys": own}
    found = layout.on_page({"pages": [page], "everyPage": every or {}}, page)
    return {position: (place, layout.goes_to(k) or k["action"]) for position, (place, k) in found.items()}


def test_a_pages_own_key_goes_before_the_one_of_every_page():
    every = {"1": key("clock"), "14": to("previous"), "15": to("next")}
    assert shown({"15": key("label")}, every, is_folder=False) == {
        "1": ("*", "clock"), "14": ("*", "previous"), "15": ("P", "label")}


@pytest.mark.parametrize("own, every, position", [
    ({}, {}, "15"),                                              # bottom right
    ({}, {"14": to("previous"), "15": to("next")}, "15"),         # page buttons make room
    ({"15": key("label")}, {}, "14"),                            # taken: the next one
    ({}, {"15": key("stop-sounds")}, "14"),                      # also by a key that stays useful in a folder
    ({str(n): key("label") for n in range(2, 16)}, {"1": key("clock")}, "1"),  # better than being locked in
    ({"3": to("back")}, {}, None), ({}, {"3": to("back")}, None),  # there is a way back already
    ({str(n): key("label") for n in range(1, 16)}, {}, None),
])
def test_a_folder_gets_a_back_key_on_its_last_free_place(own, every, position):
    added = [p for p, (place, goal) in shown(own, every).items() if place == "P" and p not in own and goal == "back"]
    assert added == ([position] if position else [])


def test_ordinary_pages_get_no_back_key():
    assert shown({}, is_folder=False) == {}


def test_a_folder_leaves_out_only_the_page_buttons_of_every_page():
    assert shown({}, {"1": to("next"), "2": to("previous"), "3": to("Two"), "4": key("clock")}) == {
        "3": ("*", "Two"), "4": ("*", "clock"), "15": ("P", "back")}


def test_a_full_folder_without_a_way_out_is_a_problem(context):
    full = {str(n): key("label") for n in range(1, 16)}
    data = {"pages": [{"name": "A"}, {"name": "Box", "folder": True, "keys": full}]}
    assert [(p["page"], p["key"]) for p in layout.problems(data, context.actions, [])] == [("Box", "15")]
    full["7"] = to("A")
    assert not layout.problems(data, context.actions, [])


def test_problems_on_every_page_are_listed_once_with_a_star(context):
    data = {**pages({}, {}), "everyPage": {"5": key("sound", "Bell", files="gone.wav")}}
    assert [(p["page"], p["key"], p["label"]) for p in layout.problems(data, context.actions, [])] == [("*", "5", "Bell")]


@pytest.mark.parametrize("settings", [None, [], "next", {"page": None}, {"page": ["x"]}, {"page": 5}])
def test_odd_settings_of_a_page_key_never_break_the_rules_for_folders(context, settings):
    page = {"name": "Box", "folder": True, "keys": {"1": {"action": "page", "settings": settings}}}
    data = {"pages": [{"name": "A"}, page], "everyPage": {"2": {"action": "page", "settings": settings}}}
    layout.on_page(data, page)
    layout.problems(data, context.actions, [])


def test_the_example_is_only_added_when_there_is_nothing(tmp_path):
    layout.add_example()
    assert layout.names() == ["example"] and layout.load("example")["pages"]
    layout.save("example", layout.empty())
    layout.add_example()
    assert layout.load("example") == layout.empty()
    (layout.LAYOUTS / "example.json").rename(layout.LAYOUTS / "Mine.json")
    layout.add_example()
    assert layout.names() == ["Mine"]
