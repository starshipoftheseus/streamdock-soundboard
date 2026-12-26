"""Links to playlists are read correctly, and start the right way. Nothing is really opened."""
import asyncio
from types import SimpleNamespace

import pytest

from soundboard import UserError, media, windows
from soundboard.action import Context
from soundboard.actions import music

ID = "37i9dQZF1DXcBWIGoYBM5M"
PL = "PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI"
APPLE = "music.apple.com/us/playlist/todays-hits/pl.f4d106fed2bd41149aaacabb233eb5eb"


@pytest.mark.parametrize("text, app", [
    (f"https://open.spotify.com/playlist/{ID}", f"spotify:playlist:{ID}"), (f"https://open.spotify.com/playlist/{ID}?si=abc&pt=1", f"spotify:playlist:{ID}"),
    (f"https://open.spotify.com/intl-de/playlist/{ID}?si=abc", f"spotify:playlist:{ID}"), (f" <open.spotify.com/user/some.body/playlist/{ID}/> ", f"spotify:playlist:{ID}"),
    (f"spotify:playlist:{ID}", f"spotify:playlist:{ID}"), (f"spotify:user:sam:playlist:{ID}", f"spotify:playlist:{ID}"),
    (f"https://open.spotify.com/album/{ID}", f"spotify:album:{ID}"), (f"spotify:track:{ID}?autoplay=false", f"spotify:track:{ID}")])
def test_spotify_links(text, app):
    link = music.read(text)
    assert (link.service, link.app) == ("Spotify", app + "?autoplay=true")
    assert link.web == f"https://open.spotify.com/{app.split(':')[1]}/{ID}"


@pytest.mark.parametrize("text, place", [
    (f"https://{APPLE}", APPLE), (f"https://{APPLE}?ls=1&app=music", APPLE), (f"https://embed.{APPLE}", APPLE),
    ("https://music.apple.com/gb/album/1989/1440935467?i=1440935808", "music.apple.com/gb/album/1989/1440935467?i=1440935808"),
    ("https://music.apple.com/de/playlist/für-elise & co/pl.u-abc123", "music.apple.com/de/playlist/f%C3%BCr-elise%20%26%20co/pl.u-abc123"),
    ("https://music.apple.com/de/playlist/f%C3%BCr/pl.u-abc", "music.apple.com/de/playlist/f%C3%BCr/pl.u-abc"),
    ("https://music.apple.com/library/playlist/p.AbC123", "music.apple.com/library/playlist/p.AbC123")])
def test_apple_music_links(text, place):
    link = music.read(text)
    assert (link.service, link.app, link.web) == ("Apple Music", f"music://{place}", f"https://{place}")


@pytest.mark.parametrize("text, web", [
    (f"https://www.youtube.com/playlist?list={PL}&si=abc", f"https://www.youtube.com/playlist?list={PL}&playnext=1"),
    (f"https://www.youtube.com/watch?v=fOT0BUpITw8&list={PL}&index=7", f"https://www.youtube.com/playlist?list={PL}&playnext=1"),  # from the start
    (f"https://youtu.be/fOT0BUpITw8?list={PL}&si=abc", f"https://www.youtube.com/playlist?list={PL}&playnext=1"),
    (f"m.youtube.com/playlist?list={PL}", f"https://www.youtube.com/playlist?list={PL}&playnext=1"),
    (f"https://music.youtube.com/playlist?list={PL}", f"https://music.youtube.com/watch?list={PL}"),
    (f"https://music.youtube.com/browse/VL{PL}", f"https://music.youtube.com/watch?list={PL}"),
    ("https://youtu.be/dQw4w9WgXcQ?si=abc", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ&start_radio=1", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ"),
    ("https://www.youtube.com/playlist?list=RDdQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ"),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=WL&index=2", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=WL")])
def test_youtube_links(text, web):
    link = music.read(text)
    assert link.service.startswith("YouTube") and (link.web, link.app) == (web, "")


@pytest.mark.parametrize("text", [
    "", "hello", "https://example.com/playlist/1", "https://open.spotify.com/", "https://open.spotify.com.example.com/playlist/abc",
    "https://www.youtube.com/", "https://www.youtube.com/watch?v=short", "https://www.youtube.com/playlist?list=a%26b%22", "http://[", "file:///C:/x",
    f"ftp://open.spotify.com/playlist/{ID}", "https://music.apple.com/us/browse", 'spotify:playlist:abc" & calc'])
def test_other_text_is_refused(text):
    with pytest.raises(UserError, match="Copy link|empty"):
        Context({"playlist": music.Playlist}).check({"action": "playlist", "settings": {"link": text}})


@pytest.fixture
def pressed(monkeypatch):
    """Press a playlist key. Returns what was opened and what the key showed."""
    opened, shown = [], []

    def press(link, installed=(), running=(), states=(), button=True):
        moments = iter(states)
        monkeypatch.setattr(music, "open_target", opened.append)
        monkeypatch.setattr(music, "open_and_press_play", lambda address: opened.append(("button", address)) or button)
        monkeypatch.setattr(windows, "opens", lambda scheme: scheme in installed)
        monkeypatch.setattr(windows, "programs", lambda: list(running))
        monkeypatch.setattr(media, "playing", lambda: [{"app": "SpotifyAB.SpotifyMusic_x!Spotify", "state": s} for s in next(moments, ())])
        monkeypatch.setattr(media, "play", lambda app: opened.append(("play", app)))
        real_sleep, failures = asyncio.sleep, []

        async def no_wait(_seconds):
            await real_sleep(0)

        async def go():
            monkeypatch.setattr(music.asyncio, "sleep", no_wait)
            app = SimpleNamespace(tasks=set(), failed=lambda _action, e: failures.append(e))
            action = music.Playlist({"link": link}, app, None, SimpleNamespace(show=lambda **look: shown.append(look)))
            await action.press()
            await asyncio.wait([action._working])
            monkeypatch.setattr(music.asyncio, "sleep", real_sleep)

        asyncio.run(go())
        if failures:
            raise failures[0]
        return opened, shown
    return press


SPOTIFY = f"https://open.spotify.com/playlist/{ID}"
START = f"spotify:playlist:{ID}?autoplay=true"


def test_youtube_opens_in_the_browser(pressed):
    assert pressed(f"https://www.youtube.com/playlist?list={PL}") == ([f"https://www.youtube.com/playlist?list={PL}&playnext=1"], [])


def test_without_the_app_the_browser_opens_and_the_key_says_what_to_do(pressed):
    opened, shown = pressed(SPOTIFY)
    assert opened == [SPOTIFY] and shown == [{"text": "Press play", "note": "in the browser"}, {"text": None, "note": None}]


def test_spotify_that_was_open_is_never_told_to_play(pressed):
    """That could go on with whatever played before."""
    assert pressed(SPOTIFY, ["spotify"], ["Spotify.exe"], [["paused"]] * 20)[0] == [START]


@pytest.mark.parametrize("states, nudged", [
    ([[], [], ["paused"], ["playing"]], False),         # it starts by itself
    ([[]] * 3 + [["paused"]] * 20, True),               # it only shows the playlist
    ([["paused"]] * 4 + [["changing"], ["playing"]], False), ([], False)])
def test_spotify_that_had_to_be_opened(pressed, states, nudged):
    opened, _shown = pressed(SPOTIFY, ["spotify"], ["explorer.exe"], states)
    assert opened == [START] + [("play", "spotify")] * nudged


def test_apple_music(pressed):
    opened, shown = pressed(f"https://{APPLE}", ["music"])
    assert opened == [("button", f"music://{APPLE}")] and shown == [{"on": True}, {"on": None}]
    _opened, shown = pressed(f"https://{APPLE}", ["music"], button=False)
    assert {"text": "Press play", "note": "in Apple Music"} in shown


class Web:
    """Stands in for aiohttp's session: {address: where it leads}."""

    def __init__(self, leads):
        self.leads, self.asked = leads, []

    def __call__(self, **_options):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_error):
        return False

    def get(self, url, allow_redirects):
        assert not allow_redirects
        self.asked.append(url)
        self.headers = {"Location": self.leads[url]} if url in self.leads else {}
        return self


def test_short_links(pressed, monkeypatch):
    web = Web({"https://spotify.link/abc": "https://spotify.app.link/abc", "https://spotify.app.link/abc": SPOTIFY + "?si=1",
               "https://spotify.link/bad": "https://open.spotify.com/", "https://spotify.link/evil": "https://example.com/x"})
    monkeypatch.setattr(music.aiohttp, "ClientSession", web)
    assert music.read("https://spotify.link/abc") is None
    assert pressed("https://spotify.link/abc", ["spotify"], ["spotify.exe"])[0] == [START]
    for short in ("bad", "evil", "gone"):
        with pytest.raises(UserError, match="couldn't be followed"):
            pressed(f"spotify.link/{short}")
    assert not any("example.com" in url or url.endswith("spotify.com/") for url in web.asked)


def test_the_key_says_which_service_it_is():
    context = Context({"playlist": music.Playlist})

    def look(link):
        return music.Playlist(context.check({"action": "playlist", "settings": {"link": link}})[1], None, None)._look(None, ())
    assert look(SPOTIFY) == {"label": "Spotify", "color": "#1DB954"} and look("spotify.link/abc") == {"label": "Spotify"}
    assert look(f"https://{APPLE}")["label"] == "Apple Music" and look(f"music.youtube.com/playlist?list={PL}")["label"] == "YouTube Music"
