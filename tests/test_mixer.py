import asyncio
import os
import threading

import numpy as np
import pytest

from conftest import make_wav
from soundboard import UserError, airplay, local
from soundboard.airplay import MixerSource
from soundboard.mixer import CONNECT_TIMEOUT_S, RATE, ClipCache, Voice, chime, mix


def clip(frames, value=1000):
    return np.full((frames, 2), value, dtype=np.int16)


def render(voice, frames):
    out = np.zeros((frames, 2), dtype=np.float32)
    voice.render(out)
    return out[:, 0]


def ms(frames):
    return frames / RATE * 1000


def test_one_shot_ends_on_the_exact_sample():
    voice = Voice(clip(10))
    assert list(render(voice, 8)) == [1000] * 8 and not voice.done
    tail = render(voice, 8)
    assert list(tail) == [1000, 1000] + [0] * 6
    assert voice.done


def test_a_sound_that_fills_the_block_exactly_is_done():
    voice = Voice(clip(8))
    render(voice, 8)
    assert voice.done


def test_loop_wraps_without_a_gap():
    ramp = np.repeat(np.arange(10, dtype=np.int16)[:, None], 2, axis=1)
    voice = Voice(ramp, loop=True)
    got = np.concatenate([render(voice, 25), render(voice, 25)])
    assert list(got) == [i % 10 for i in range(50)]
    assert not voice.done


def test_fade_in_reaches_the_gain_and_stays():
    voice = Voice(clip(1000), gain=0.5, fade_ms=ms(100))
    got = render(voice, 200)
    assert 0 < got[0] < got[50] < got[99]
    assert got[99:] == pytest.approx(500, abs=0.01)


def test_fade_out_then_done():
    voice = Voice(clip(10), loop=True)
    voice.fade_to(0.0, ms(100), stop=True)
    got = render(voice, 60)
    assert not voice.done and 0 < got[-1] < got[0] < 1000
    assert render(voice, 60)[-1] == 0
    assert voice.done


def test_stop_during_fade_in_goes_down_from_where_it_was():
    voice = Voice(clip(10), loop=True, fade_ms=ms(100))
    level = render(voice, 50)[-1]
    voice.fade_to(0.0, ms(100), stop=True)
    got = render(voice, 100)
    assert got.max() <= level and got[-1] == 0
    assert voice.done


def test_stop_before_the_first_frame_stays_silent():
    voice = Voice(clip(100), fade_ms=500)
    voice.fade_to(0.0, 500, stop=True)
    assert not render(voice, 10).any()
    assert voice.done


def test_stop_without_a_fade_is_immediate():
    voice = Voice(clip(100), loop=True)
    voice.fade_to(0.0, 0, stop=True)
    assert voice.done


def read(source, frames):
    return asyncio.run(source.readframes(frames))


def test_mixer_adds_voices_clips_and_drops_finished_ones():
    voices = {"a": Voice(clip(4, 30000)), "b": Voice(clip(100, 30000), loop=True)}
    data = read(MixerSource(voices), 8)
    assert len(data) == 8 * 2 * 2
    got = np.frombuffer(data, dtype=">i2")[::2]
    assert list(got) == [32767] * 4 + [30000] * 4
    assert list(voices) == ["b"]


def test_mixer_clips_negative_and_is_big_endian():
    voices = {k: Voice(clip(4, -30000)) for k in "ab"}
    assert read(MixerSource(voices), 1) == b"\x80\x00\x80\x00"
    assert read(MixerSource({"a": Voice(clip(4, 1))}), 1) == b"\x00\x01\x00\x01"


def test_mixer_is_silence_when_empty_and_ends_only_when_closed():
    started = []
    source = MixerSource({}, lambda: started.append(1))
    assert read(source, 4) == bytes(16)
    assert read(source, 4) == bytes(16)
    assert started == [1]
    source.closed = True
    assert read(source, 4) == source.NO_FRAMES


def test_the_stream_ends_after_the_pc_slept_instead_of_catching_up(monkeypatch):
    now, gaps = [1000.0], []
    monkeypatch.setattr(airplay.time, "monotonic", lambda: now[0])
    voices = {"rain": Voice(clip(100), loop=True)}
    source = MixerSource(voices, on_gap=lambda: gaps.append(1))
    assert read(source, 4) and read(source, 4)
    now[0] += 1  # a busy PC is no reason
    assert read(source, 4) and not gaps
    now[0] += 8 * 3600
    assert read(source, 4) == read(source, 4) == source.NO_FRAMES
    assert gaps == [1] and voices  # the loop goes on once connected again


def test_pyatv_takes_the_mixer_as_it_is():
    source = MixerSource({})

    async def open_it():
        return await airplay.raop.open_source(source, RATE, 2, 2)

    assert asyncio.run(open_it()) is source


@pytest.fixture
def decodes(monkeypatch):
    calls, real = [], ClipCache._decode

    def counting(path):
        calls.append(path.name)
        threading.Event().wait(0.02)  # long enough for a second request to arrive
        return real(path)

    monkeypatch.setattr(ClipCache, "_decode", staticmethod(counting))
    return calls


def test_two_requests_at_once_decode_once(sounds, decodes):
    async def scenario():
        cache = ClipCache()
        a, b = await asyncio.gather(cache.get(sounds / "ding.wav"), cache.get(sounds / "ding.wav"))
        assert a is b and await cache.get(sounds / "ding.wav") is a

    asyncio.run(scenario())
    assert decodes == ["ding.wav"]


def test_a_replaced_file_is_read_again(sounds, decodes):
    async def scenario():
        cache, path = ClipCache(), sounds / "ding.wav"
        before = len(await cache.get(path))
        make_wav(path, seconds=0.3)
        os.utime(path, (1, 1))
        assert len(await cache.get(path)) > before

    asyncio.run(scenario())
    assert len(decodes) == 2


def test_cache_drops_the_least_recently_used(sounds):
    paths = [make_wav(sounds / f"{n}.wav", seconds=0.1) for n in "abc"]

    async def scenario():
        cache = ClipCache(max_bytes=2 * 4410 * 4)
        for path in (paths[0], paths[1], paths[0], paths[2]):
            await cache.get(path)
        assert [key[0].name for key in cache.clips] == ["a.wav", "c.wav"]

    asyncio.run(scenario())


@pytest.mark.parametrize("content", [None, b"not audio"])
def test_bad_files_are_readable_errors_and_can_be_retried(sounds, content):
    path = sounds / "bad.wav"
    if content:
        path.write_bytes(content)

    async def scenario():
        cache = ClipCache()
        for _ in range(2):
            with pytest.raises(UserError, match="bad.wav"):
                await cache.get(path)
        make_wav(path)
        assert len(await cache.get(path))

    asyncio.run(scenario())


def test_mix_applies_the_volume():
    got = mix({"a": Voice(clip(4, 1000), loop=True)}, 4, gain=0.25)
    assert got.dtype == np.int16 and set(got.flat) == {250}


def test_a_start_position_skips_into_the_sound():
    ramp = np.repeat(np.arange(100, dtype=np.int16)[:, None], 2, axis=1)
    assert list(render(Voice(ramp, start_s=10 / RATE), 3)) == [10, 11, 12]
    assert Voice(ramp, start_s=99).pos == 99  # past the end: the last frame, not an error


def test_a_repeating_sound_comes_back_to_its_start_position():
    ramp = np.repeat(np.arange(100, dtype=np.int16)[:, None], 2, axis=1)
    assert list(render(Voice(ramp, loop=True, start_s=96 / RATE), 7)) == [96, 97, 98, 99, 96, 97, 98]


def test_one_shots_that_wait_too_long_go_stale():
    once, loop, cut_off = Voice(clip(100)), Voice(clip(100), loop=True), Voice(clip(100))
    render(cut_off, 1)
    assert not once.stale and not cut_off.stale
    for voice in (once, loop, cut_off):
        voice.heard -= CONNECT_TIMEOUT_S + 3
    assert (once.stale, loop.stale, cut_off.stale) == (True, False, True)
    render(cut_off, 1)  # playing again after all
    assert not cut_off.stale


def test_chime_has_one_ding_per_count():
    one, three = chime(1), chime(3)
    assert len(three) == 3 * len(one) and len(one) == pytest.approx(RATE * 0.5, abs=2)
    assert np.abs(one).max() > 10000 and (three[:, 0] == three[:, 1]).all()


def test_a_sound_with_no_samples_is_refused(sounds):
    make_wav(sounds / "empty.wav", seconds=0)
    with pytest.raises(UserError, match="empty.wav"):
        asyncio.run(ClipCache().get(sounds / "empty.wav"))


def test_this_pc_opens_the_output_and_closes_it_when_idle():
    async def scenario():
        speaker = local.LocalSpeaker(50)
        speaker.play(1, Voice(clip(RATE // 10), gain=1.0))
        await asyncio.wait_for(speaker.ready.wait(), 1)
        assert speaker.state == "streaming"
        device = speaker._device
        assert isinstance(device, local.SilentDevice)
        speaker.close_if_idle()
        assert speaker._device  # only just used
        speaker.voices.clear()
        speaker.last_used -= local.IDLE_CLOSE_S + 1
        speaker.close_if_idle()
        assert speaker.state == "idle" and not speaker.ready.is_set() and not device._go
        speaker.play(2, Voice(clip(4)))
        await speaker.shut_down()
        assert speaker.state == "idle" and not speaker.voices

    asyncio.run(scenario())


def test_stopping_on_this_pc_before_the_output_is_open_forgets_the_sound():
    async def scenario():
        speaker = local.LocalSpeaker()
        speaker.play(1, Voice(clip(100), loop=True))
        speaker.stop(1, 500)
        assert not speaker.voices
        await speaker.shut_down()

    asyncio.run(scenario())


class DeadDevice:
    """Like headphones that were pulled out: opened fine, and then never asks for sound."""

    opened = 0

    def start(self, _source):
        DeadDevice.opened += 1

    def close(self):
        pass


@pytest.mark.parametrize("noticed_by", ["a look every few seconds", "the next key"])
def test_a_sound_output_that_stops_working_is_opened_again(monkeypatch, noticed_by):
    monkeypatch.setattr(local, "open_device", DeadDevice)
    DeadDevice.opened = 0

    async def scenario():
        speaker = local.LocalSpeaker()
        speaker.play(1, Voice(clip(100), loop=True))
        await asyncio.wait_for(speaker.ready.wait(), 1)
        if noticed_by == "the next key":
            speaker._asked -= local.STUCK_S + 1
        else:
            speaker.close_if_idle()
            assert speaker.voices  # it may only just have been opened
            speaker.close_if_idle()
            assert not speaker.voices and not speaker.ready.is_set() and speaker.state == "idle"
        speaker.play(2, Voice(clip(100)))
        await asyncio.wait_for(speaker.ready.wait(), 1)
        assert list(speaker.voices) == [2] and DeadDevice.opened == 2
        await speaker.shut_down()

    asyncio.run(scenario())


def test_a_working_sound_output_is_left_alone():
    async def scenario():
        speaker = local.LocalSpeaker()
        speaker.play(1, Voice(clip(100), loop=True))
        await asyncio.wait_for(speaker.ready.wait(), 1)
        for _ in range(3):
            await asyncio.sleep(0.05)
            speaker.close_if_idle()
        assert speaker.voices and speaker.ready.is_set()
        await speaker.shut_down()

    asyncio.run(scenario())
