"""Player and airplay.Speaker against a pretend pyatv: what key presses do while speakers connect, fail or drop."""
import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from conftest import make_config
from soundboard import UserError, airplay, mixer, player as playing

NAMES = ("Kitchen", "Office")


class Atv:
    """A connected speaker: reads the mixer until it ends, like pyatv's stream_file."""

    def __init__(self, name):
        self.name, self.closed, self.volume, self.heard, self.broken = name, False, None, [], False
        self.audio = SimpleNamespace(set_volume=self._set_volume)
        self.stream = SimpleNamespace(stream_file=self._stream)

    async def _set_volume(self, volume):
        self.volume = volume

    async def _stream(self, mixer):
        while not self.broken:
            data = await mixer.readframes(352)
            if not data:
                return
            self.heard.append(any(data))
            await asyncio.sleep(0.005)
        raise ConnectionResetError("speaker went away")

    def close(self):
        self.closed = True
        return set()


class Network:
    def __init__(self):
        self.speakers = {name: f"addr-{name}" for name in NAMES}  # name on the network -> address
        self.scans, self.connections = [], []
        self.gate = None  # an Event that holds back connecting

    async def scan(self, _loop, timeout=5, hosts=None):
        self.scans.append(hosts)
        return [SimpleNamespace(name=n, address=a) for n, a in self.speakers.items() if hosts is None or a in hosts]

    async def connect(self, conf, _loop, protocol=None):
        if self.gate:
            await self.gate.wait()
        atv = Atv(conf.name)
        self.connections.append(atv)
        return atv


@pytest.fixture
def net(monkeypatch):
    network = Network()
    monkeypatch.setattr(airplay.pyatv, "scan", network.scan)
    monkeypatch.setattr(airplay.pyatv, "connect", network.connect)
    monkeypatch.setattr(playing, "CONNECT_TIMEOUT_S", 0.3)
    monkeypatch.setattr(airplay, "MAX_RETRY_S", 0.05)
    return network


def run(scenario, **cfg):
    async def main():
        player = playing.Player(make_config(**cfg))
        try:
            await asyncio.wait_for(scenario(player), 5)
        finally:
            await player.shut_down()

    asyncio.run(main())


async def until(condition):
    deadline = time.monotonic() + 2
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        await asyncio.sleep(0.01)


async def play(player, speaker, owner="a", loop=False):
    """One press: a new job with one sound. Returns the job and what play() said."""
    job = player.job(owner, owner, speaker, loop)
    return job, await player.play(job, ["ding.wav"], loop)


def press(player, speaker, owner="a", loop=False):
    return asyncio.ensure_future(play(player, speaker, owner, loop))


def voices(player, name="Kitchen"):
    return player.speakers[name].voices


def heard(net):
    return any(any(atv.heard) for atv in net.connections)


def test_connects_on_the_first_play(net, sounds):
    async def scenario(player):
        kitchen = player.speakers["Kitchen"]
        assert net.connections == [] and kitchen.state == "idle"
        _job, length = await play(player, "Kitchen")
        assert length == pytest.approx(0.2) and kitchen.state == "streaming"
        await until(lambda: heard(net) and not kitchen.voices)
        await play(player, "Kitchen", "b")
        assert len(net.connections) == 1 and net.connections[0].volume == 40

    run(scenario)


def test_stop_while_decoding_never_starts_the_sound(net, sounds, monkeypatch):
    release, real = threading.Event(), mixer.ClipCache._decode
    monkeypatch.setattr(mixer.ClipCache, "_decode", staticmethod(lambda p: release.wait(2) and real(p)))

    async def scenario(player):
        pressed = press(player, "Kitchen")
        await until(lambda: player.clips.busy)
        assert player.busy_owners() == {"a"}  # the key lights up while the sound is still being read
        player.stop_all(owner="a")
        release.set()
        job, length = await pressed
        await asyncio.sleep(0.05)
        assert length is None and not net.connections and not voices(player) and not player.alive(job)

    run(scenario)


@pytest.mark.parametrize("stop", [lambda p: p.stop(next(iter(p.jobs.values()))), lambda p: p.stop_all()],
                         ids=["stop", "stop_all"])
def test_stop_while_connecting_never_starts_the_sound(net, sounds, stop):
    async def scenario(player):
        net.gate = asyncio.Event()
        pressed = press(player, "Kitchen", loop=True)
        await until(lambda: voices(player))
        stop(player)
        assert (await pressed)[1] is None
        net.gate.set()
        await until(lambda: net.connections and len(net.connections[0].heard) > 3)
        assert not heard(net)

    run(scenario)


def test_unreachable_speaker_raises_a_readable_error_and_nothing_plays_late(net, sounds):
    async def scenario(player):
        del net.speakers["Kitchen"]
        with pytest.raises(UserError) as e:
            await play(player, "Kitchen")
        assert "Kitchen" in str(e.value) and "not found" in str(e.value) and "Office" in str(e.value)
        assert not voices(player)
        net.speakers["Kitchen"] = "addr-Kitchen"  # it comes back
        await asyncio.sleep(0.15)
        assert not heard(net)

    run(scenario)


def test_a_speaker_that_never_answers_times_out(net, sounds):
    async def scenario(player):
        net.gate = asyncio.Event()
        with pytest.raises(UserError, match="Kitchen"):
            await play(player, "Kitchen")
        net.gate.set()
        await until(lambda: net.connections and len(net.connections[0].heard) > 3)
        assert not heard(net)

    run(scenario)


def test_one_unreachable_speaker_does_not_play_late(net, sounds):
    async def scenario(player):
        del net.speakers["Office"]
        await play(player, "all")  # the kitchen is enough
        office = player.speakers["Office"]
        [voice] = office.voices.values()
        voice.heard -= 60  # a long time later
        office.forget_stale()
        assert not office.voices

    run(scenario)


@pytest.mark.parametrize("how", ["drop", "error"])
def test_a_loop_survives_a_dropped_stream(net, sounds, how):
    async def scenario(player):
        kitchen = player.speakers["Kitchen"]
        job, _ = await play(player, "Kitchen", loop=True)
        if how == "drop":
            kitchen.drop("test")
        else:
            net.connections[0].broken = True
        await until(lambda: len(net.connections) == 2 and any(net.connections[1].heard))
        assert net.connections[0].closed and kitchen.voices and player.playing() == [job]

    run(scenario)


def test_idle_speakers_are_disconnected_but_busy_ones_are_not(net, sounds):
    async def scenario(player):
        kitchen = player.speakers["Kitchen"]
        job, _ = await play(player, "Kitchen", loop=True)
        kitchen.last_used -= 100
        kitchen.close_if_idle(10)
        assert kitchen.ready.is_set()  # still playing
        player.stop(job, 0)
        await until(lambda: not kitchen.voices)
        kitchen.close_if_idle(10)
        await until(lambda: net.connections[0].closed and kitchen._task.done())
        assert kitchen.state == "idle" and len(net.connections) == 1

    run(scenario)


def test_a_press_during_disconnect_reconnects(net, sounds):
    async def scenario(player):
        kitchen = player.speakers["Kitchen"]
        await play(player, "Kitchen")
        await until(lambda: not kitchen.voices)
        kitchen.close_stream()
        await play(player, "Kitchen", "b")
        await until(lambda: len(net.connections) == 2 and any(net.connections[1].heard))

    run(scenario)


def test_idle_minutes_zero_connects_at_once(net):
    async def scenario(player):
        await until(lambda: all(player.speakers[n].ready.is_set() for n in NAMES))
        assert not player.speakers["local"].ready.is_set()

    run(scenario, idleMinutes=0)


def test_shut_down_ends_the_stream(net, sounds):
    async def scenario(player):
        kitchen = player.speakers["Kitchen"]
        await play(player, "Kitchen", loop=True)
        await player.shut_down()
        assert kitchen._task.done() and not kitchen._task.cancelled()  # ended, not just killed
        assert net.connections[0].closed and not kitchen.voices

    run(scenario)


def test_shut_down_while_still_connecting_returns(net, sounds):
    async def scenario(player):
        net.gate = asyncio.Event()
        pressed = press(player, "Kitchen")
        await until(lambda: voices(player))
        await player.shut_down()
        assert player.speakers["Kitchen"]._task.done()
        assert (await pressed)[1] is None

    run(scenario)


@pytest.mark.parametrize("configured, network", [
    ("Sam's Room", "Sam’s Room"), ("Sam’s Room", "Sam's Room"), ("Küche", "Ku\u0308che"), ("kitchen ", "Kitchen"),
])
def test_speaker_names_are_matched_as_read(net, sounds, configured, network):
    async def scenario(player):
        net.speakers = {network: "addr"}
        await play(player, configured)

    run(scenario, speakers={configured: {}}, defaultSpeaker=configured)


def test_a_stale_address_falls_back_to_a_full_search(net, sounds):
    async def scenario(player):
        player.speakers["Kitchen"].addresses.save("Kitchen", "old-address")
        await play(player, "Kitchen")
        assert net.scans == [["old-address"], None]
        assert airplay.AddressBook().known["Kitchen"] == "addr-Kitchen"

    run(scenario)


def test_the_same_key_twice_while_connecting(net, sounds):
    async def scenario(player):
        net.gate = asyncio.Event()
        first, second = press(player, "Kitchen"), press(player, "Kitchen")
        await until(lambda: len(voices(player)) == 2)
        net.gate.set()
        (one, _), (two, _) = await asyncio.gather(first, second)
        assert one.id != two.id

    run(scenario)


# ---- which speakers ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("wanted, names", [
    ("default", ["Kitchen"]), (None, ["Kitchen"]), ("", ["Kitchen"]), ([], ["Kitchen"]), ("local", ["local"]),
    ("Office", ["Office"]), ("all", ["Kitchen", "Office"]), (["Office", "local", "Office"], ["Office", "local"]),
    (["default", "all"], ["Kitchen", "Office"]),
])
def test_pick(net, wanted, names):
    async def scenario(player):
        assert player.pick(wanted) == names

    run(scenario)


def test_pick_random_takes_one_of_the_real_speakers(net, monkeypatch):
    async def scenario(player):
        assert {player.pick("random")[0] for _ in range(100)} == {"Kitchen", "Office"}
        assert len(player.pick("random")) == 1

    run(scenario)


def test_pick_random_never_takes_the_same_speaker_twice_in_a_row(net):
    """So that a sound seems to move from room to room instead of staying put."""
    async def scenario(player):
        picked = [player.pick("random")[0] for _ in range(20)]
        assert not any(a == b for a, b in zip(picked, picked[1:]))

    run(scenario)


def test_without_speakers_everything_goes_to_this_pc(net, sounds):
    async def scenario(player):
        assert player.pick("all") == player.pick("random") == player.pick("default") == ["local"]
        job, length = await play(player, "default")
        assert job.speakers == ["local"] and length

    run(scenario, speakers={}, defaultSpeaker="local")


def test_an_unknown_speaker_is_named(net, sounds):
    async def scenario(player):
        with pytest.raises(UserError, match="Attic.*Yours: Kitchen, Office"):
            player.job("a", speaker="Attic")
        assert not player.jobs

    run(scenario)


# ---- jobs ----------------------------------------------------------------------------------------------------------
def test_stop_all_can_choose_by_group_and_owner(net, sounds):
    async def scenario(player):
        jobs = {owner: player.job(owner, speaker="Kitchen", group="music" if owner == "m" else None) for owner in "abm"}
        for job in jobs.values():
            await player.play(job, ["ding.wav"], loop=True)
        player.stop_all(0, group="music")
        assert player.busy_owners() == {"a", "b"}
        player.stop_all(0, owner="a")
        assert player.busy_owners() == {"b"} and player.playing("b") == [jobs["b"]] and not player.playing("a")
        player.stop_all(0)
        assert not player.busy_owners()

    run(scenario)


def test_tidy_forgets_what_has_ended(net, sounds):
    async def scenario(player):
        done, _ = await play(player, "Kitchen")
        loop, _ = await play(player, "Kitchen", "b", loop=True)
        await until(lambda: not player.alive(done))
        player.tidy()
        assert list(player.jobs) == [loop.id]

    run(scenario)


def test_stopping_a_job_cancels_its_waiting_layers(net, sounds):
    async def scenario(player):
        job = player.job("a", speaker="Kitchen")
        task = player.run(job, asyncio.sleep(5))
        assert player.alive(job)
        player.stop(job)
        await asyncio.sleep(0.01)
        assert task.cancelled() and not player.alive(job)

    run(scenario)


def test_new_settings_keep_what_did_not_change(net, sounds):
    async def scenario(player):
        kitchen, office = player.speakers["Kitchen"], player.speakers["Office"]
        await play(player, "Kitchen", loop=True)
        player.configure(make_config(speakers={"Kitchen": {"volume": 70}, "Attic": {"volume": 20}}, localVolume=30))
        await asyncio.sleep(0.02)
        assert player.speakers["Kitchen"] is kitchen and kitchen.voices and kitchen.ready.is_set()
        assert net.connections[0].volume == 70 and player.speakers["local"].volume == 30
        assert "Office" not in player.speakers and office.state == "idle"
        assert player.status()["Attic"] == {"state": "idle", "volume": 20, "latencyMs": 500}
        player.configure(make_config(speakers={"Kitchen": {"volume": 70, "latencyMs": 900}}))
        assert kitchen.latency_ms == 900 and not kitchen.ready.is_set()  # reconnects with the new buffer size
        await until(lambda: len(net.connections) == 2 and any(net.connections[1].heard))

    run(scenario)


def test_test_dings_count_up_per_speaker(net):
    async def scenario(player):
        assert await player.test(None) == {"Kitchen": 1, "Office": 2}
        assert await player.test("Office") == {"Office": 2}

    run(scenario)


def test_test_says_which_speaker_is_missing(net):
    async def scenario(player):
        del net.speakers["Office"]
        with pytest.raises(UserError, match="Office"):
            await player.test(None)

    run(scenario)
