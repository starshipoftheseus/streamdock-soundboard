"""The MCP server: the protocol, and every tool against the made-up server from test_cli."""
import base64
import io
import json
import sys
from urllib.parse import unquote

import pytest

from soundboard import config, layout, mcp, pack
from test_cli import PNG, TOKEN, home, server  # noqa: F401 (fixtures)


def rpc(method, params=None, ident=1):
    return mcp.handle({"jsonrpc": "2.0", "id": ident, "method": method, **({} if params is None else {"params": params})})


def tool(name, **arguments):
    result = rpc("tools/call", {"name": name, "arguments": arguments})["result"]
    content = result["content"][0]
    if content["type"] == "image":
        return result["isError"], base64.b64decode(content["data"])
    return result["isError"], content["text"] if result["isError"] else json.loads(content["text"])


@pytest.mark.parametrize("asked, given", [("2024-11-05", "2024-11-05"), ("2025-03-26", "2025-03-26"),
                                          ("2025-06-18", "2025-06-18"), ("1999-01-01", "2025-06-18")])
def test_initialize(asked, given):
    result = rpc("initialize", {"protocolVersion": asked, "capabilities": {}})["result"]
    assert result["protocolVersion"] == given and result["capabilities"] == {"tools": {}}


def test_protocol():
    assert rpc("ping")["result"] == {}
    assert mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert mcp.handle({"jsonrpc": "2.0", "id": 5, "result": {}}) is None
    assert rpc("nothing/here")["error"]["code"] == -32601
    assert rpc("tools/call", {"name": "nope"})["error"]["code"] == -32602
    assert rpc("tools/call", [1])["error"]["code"] == -32602
    assert mcp.handle_line("{oops")["error"]["code"] == -32700
    assert mcp.handle_line("5")["error"]["code"] == -32600
    assert [r["id"] for r in mcp.handle_line('[{"jsonrpc":"2.0","id":7,"method":"ping"},{"jsonrpc":"2.0","method":"x"}]')] == [7]


def test_stdout_carries_only_messages(monkeypatch):
    out = io.BytesIO()
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": "é", "method": "tools/list"}]

    class Stream:
        def __init__(self, buffer):
            self.buffer = buffer

    monkeypatch.setattr(sys, "stdin", Stream(io.BytesIO("".join(json.dumps(m) + "\n\n" for m in lines).encode())))
    monkeypatch.setattr(sys, "stdout", Stream(out))
    assert mcp.main() == 0
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, "é"]


def test_tool_list():
    tools = {t["name"]: t for t in rpc("tools/list")["result"]["tools"]}
    assert set(tools) == {"deck_status", "see_deck", "list_actions", "list_sounds", "get_layout", "set_keys", "edit_pages",
                          "use_layout", "show_page", "press_key", "run_action", "play_test", "stop_sounds",
                          "guide", "find_speakers", "get_settings", "change_settings", "add_files", "add_pack"}
    for t in tools.values():
        assert t["description"] and t["inputSchema"]["type"] == "object"
        assert set(t["annotations"]) >= {"readOnlyHint", "destructiveHint"}
    assert tools["see_deck"]["annotations"]["readOnlyHint"] and tools["press_key"]["annotations"]["destructiveHint"]


def test_looking(server):  # noqa: F811
    assert tool("see_deck") == (False, PNG)
    assert tool("see_deck", key="s1")[1] == PNG and server.sent[-1][1] == "/api/picture/s1.png"
    status = tool("deck_status")[1]
    assert status["server"]["running"] and TOKEN not in json.dumps(status)
    assert [a["id"] for a in tool("list_actions", action="say")[1]["actions"]] == ["say"]
    assert [s["name"] for s in tool("list_sounds", search="rain")[1]["sounds"]] == ["Rain"]
    reply = tool("get_layout")[1]
    assert reply["name"] == reply["active"] == "example" and reply["problems"] == []


def test_set_keys(server):  # noqa: F811
    failed, reply = tool("set_keys", page="Main", keys={"1": None, "2": {"action": "say"}})
    assert not failed and list(reply["keys"]) == ["2"] and reply["problems"][0]["key"] == "2"
    assert tool("set_keys", page="New", keys={})[0]
    assert not tool("set_keys", page="New", keys={"1": {"action": "page"}}, create_page=True)[0]
    assert not tool("set_keys", page=None, keys={"s2": {"action": "say"}})[0]
    assert layout.load("example")["side"] == {"2": {"action": "say"}}


def test_edit_pages(server):  # noqa: F811
    tool("set_keys", page="Main", keys={"15": {"action": "page", "settings": {"page": "Main"}}})
    failed, reply = tool("edit_pages", rename={"Main": "Home"}, add=["Two", "Three"], delete=["Three"], order=["Two", "Home"])
    assert not failed and reply["pages"] == ["Two", "Home"]
    assert layout.load("example")["pages"][1]["keys"]["15"]["settings"] == {"page": "Home"}
    assert tool("edit_pages", delete=["Nope"])[0]
    assert tool("edit_pages", order=["Home"])[0]


def test_doing(server):  # noqa: F811
    for name, arguments in (("use_layout", {"layout": "example"}), ("show_page", {"page": "next"}), ("press_key", {"key": "3"}),
                            ("run_action", {"action": "say"}), ("play_test", {}), ("stop_sounds", {})):
        assert not tool(name, **arguments)[0], name
    failed, text = tool("run_action", action="nope")
    assert failed and "no action" in text


def test_bad_arguments_and_no_setup(server):  # noqa: F811
    assert tool("set_keys", page="Main")[0]
    assert tool("show_page", page=3)[0]
    assert tool("stop_sounds", now=True)[0]
    assert server.sent == []
    config.FILE.unlink()
    failed, text = tool("deck_status")
    assert failed and "setup" in text


def test_every_page_and_folders(server):  # noqa: F811
    buttons = {"14": {"action": "page", "settings": {"page": "previous"}}, "15": {"action": "page", "settings": {"page": "next"}}}
    failed, reply = tool("set_keys", page="*", keys=buttons)
    assert not failed and reply["keys"] == buttons and reply["problems"] == []
    assert not tool("set_keys", page="Bells", create_folder=True, keys={"1": {"action": "say", "settings": {"text": "a"}}})[0]
    assert layout.folders(layout.load("example")) == ["Bells"]
    opener = {"action": "folder", "settings": {"page": "Bells"}}
    macro = {"action": "macro", "settings": {"steps": [{"action": "page", "settings": {"page": "Bells"}}]}}
    tool("set_keys", page="Main", keys={"2": opener})
    tool("set_keys", page="*", keys={"12": opener})
    failed, reply = tool("get_layout", page="Bells")
    assert not failed and reply["shown"]["15"] == {"from": "Bells", "key": layout.BACK} and reply["shown"]["12"]["from"] == "*"
    assert "14" not in reply["shown"]
    assert list(tool("get_layout", page="*")[1]["shown"]) == ["14", "15", "12"]
    assert tool("get_layout", page="Nope")[0]

    data = layout.load("example")
    data["side"] = {"1": {"action": "label"}}
    data["pages"][1]["keys"]["3"] = macro  # inside a folder, inside a macro
    layout.save("example", data)
    failed, reply = tool("edit_pages", rename={"Bells": "Chimes"}, add_folders=["Spare"])
    assert not failed and reply["folders"] == ["Chimes", "Spare"]
    data = layout.load("example")
    assert data["pages"][0]["keys"]["2"]["settings"] == data["everyPage"]["12"]["settings"] == {"page": "Chimes"}
    assert data["pages"][1]["keys"]["3"]["settings"]["steps"][0]["settings"] == {"page": "Chimes"}

    failed, reply = tool("edit_pages", delete=["Chimes"])
    assert not failed and reply["pointed_to_deleted"] == [{"page": "Main", "key": "2"}, {"page": "*", "key": "12"}]
    assert tool("edit_pages", delete=["*"])[0]


def test_pressing_and_showing_every_page(server):  # noqa: F811
    tool("set_keys", page="*", keys={"13": {"action": "say", "settings": {"text": "a"}}})
    assert not tool("press_key", key="13", page="*")[0]
    assert server.sent[-1][2] == {"key": "13", "page": "Main"}
    assert tool("press_key", key="2", page="*")[0]
    failed, text = tool("show_page", page="*")
    assert failed and "every page" in text


def test_the_guide(monkeypatch):
    text = rpc("tools/call", {"name": "guide"})["result"]["content"][0]["text"]
    assert text.startswith("## For the assistant") and "Rules" in text
    known = set(mcp.TOOLS)
    assert known >= {"find_speakers", "add_files", "change_settings"} and all(f"`{name}`" in text for name in ("find_speakers", "add_files", "add_pack", "change_settings"))
    assert "guide" in mcp.INSTRUCTIONS


def test_set_up_message(tmp_path):
    def parts(root):
        text = mcp.setup(root)
        assert TOKEN not in text
        return text, json.loads(text[text.index("{"):text.rindex("}") + 1])["mcpServers"]["streamdock-soundboard"]
    text, server_ = parts(tmp_path)
    assert server_["env"] == {"PYTHONPATH": str(tmp_path)} and server_["args"][0] == "-P"
    assert f'--env "PYTHONPATH={tmp_path}" "--" "{tmp_path}' in text
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "python.exe").touch()
    text, server_ = parts(tmp_path)
    assert server_ == {"command": str(tmp_path / "python" / "python.exe"), "args": ["-m", "soundboard", "mcp"]} and "--env" not in text


def test_adding_files(tmp_path, monkeypatch):
    sent = []

    def request(_cfg, method, path, body=None, timeout=0, raw=False):
        sent.append((method, path, body))
        if path == "/api/actions":
            return {"actions": [{"id": "sound"}]}
        if path.startswith("/api/layouts/"):
            return {"data": {"pages": [{"name": "A", "keys": {"1": {"action": "command", "settings": {"command": "dir"}}}}]}}
        return {"ok": path, "layouts": ["Game"]}
    monkeypatch.setattr(mcp, "_cfg", dict)
    monkeypatch.setattr(mcp.supervisor, "request", request)
    for name in ("rain & wind.mp3", "my (cat).gif", "notes.txt", "Pack.zip"):
        (tmp_path / name).write_bytes(b"x")
    files = [str(tmp_path / n) for n in ("rain & wind.mp3", "my (cat).gif", "notes.txt", "gone.mp3")] + ["relative.mp3", r"\\pc\share\a.mp3"]
    failed, reply = tool("add_files", files=files, folder="Weather")
    assert not failed and [(m, p, b) for m, p, b in sent] == [("PUT", "/api/sounds/Weather/rain%20%26%20wind.mp3", b"x"), ("PUT", "/api/icons/my%20cat.gif", b"x")]
    assert len(reply["problems"]) == 4
    failed, reply = tool("add_pack", file=str(tmp_path / "Pack.zip"))
    assert not failed and reply["acts_on_this_pc"]["Game"][0]["detail"] == "dir"
    assert tool("add_pack", file=str(tmp_path / "notes.txt"))[0]
    (tmp_path / "Tom's pack (1).zip").write_bytes(b"x")  # as browsers name a second download
    assert not tool("add_pack", file=str(tmp_path / "Tom's pack (1).zip"))[0]
    assert pack.check_name(unquote(next(p for _m, p, _b in reversed(sent) if "/packs/" in p).rpartition("/")[2]))
