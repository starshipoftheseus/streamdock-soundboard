"""Makes the demo sounds in sounds/demo/ from scratch. Run: python tools/make_demo_sounds.py

Every sound is calculated here, nothing is recorded or borrowed, so they are public domain (CC0).
Loops are built "in a circle": whatever runs off the end comes back at the start, so they repeat without a seam."""
import wave
import zlib
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent.parent / "sounds" / "demo"
RATE = 44100
PEAK = 10 ** (-3 / 20)  # -3 dBFS, leaves a little headroom


# ---- building blocks ----------------------------------------------------------------------------------------

def times(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def noise(rng, n, low, high, tilt=0.0):
    """Noise between two frequencies. It repeats perfectly after n samples.
    tilt: 0 is bright (white), 0.5 softer (pink), 1 rumbly (brown)."""
    f = np.fft.rfftfreq(n, 1 / RATE)
    f[0] = 1
    shape = f ** -tilt / (1 + (low / f) ** 4) / (1 + (f / high) ** 4)
    shape[0] = 0
    x = np.fft.irfft(shape * np.exp(2j * np.pi * rng.random(len(f))), n)
    return x / np.abs(x).max()


def swell(rng, n, speed):
    """A slow random curve from 0 to 1 that also repeats after n samples. speed is in Hz."""
    x = noise(rng, n, 0.05, speed)
    return (x - x.min()) / np.ptp(x)


def wrap(n, cycles_per_second):
    """The nearest frequency that fits a whole number of times into a loop of n samples."""
    return round(cycles_per_second * n / RATE) * RATE / n


def add(track, sound, at):
    """Mix a sound in at a time; the part past the end carries on at the start."""
    where = (round(at * RATE) + np.arange(len(sound))) % len(track)
    np.add.at(track, where, sound)


def fade(x, start=0.003, end=0.03):
    a, b = round(start * RATE), round(end * RATE)
    x[:a] *= np.linspace(0, 1, a)
    x[-b:] *= np.linspace(1, 0, b)
    return x


def quiet_start(loop, within=None):
    """Turn a loop round so that it begins at its quietest point: no click when it is switched on.
    within: only look this many seconds back from the end, so that music still begins on the beat."""
    first = 0 if within is None else len(loop) - round(within * RATE)
    step = np.abs(loop - np.roll(loop, 1))
    return np.roll(loop, -(first + int(np.argmin((np.abs(loop) + step)[first:]))))


def ring(seconds, partials, attack=0.002):
    """A struck object: partials are (frequency, loudness, seconds to die away)."""
    t = times(seconds)
    x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t / d) for f, a, d in partials)
    return x * np.minimum(1, t / attack)


# ---- loops --------------------------------------------------------------------------------------------------

def rain(rng):
    n = 8 * RATE
    x = 0.5 * noise(rng, n, 400, 7000, 0.4) * (0.85 + 0.15 * swell(rng, n, 1.5))
    for _ in range(900):  # single drops close by
        t = times(0.012)
        drop = np.sin(2 * np.pi * rng.uniform(1500, 5000) * t) * np.exp(-t / 0.0025)
        add(x, fade(drop, 0.001, 0.002) * rng.uniform(0.02, 0.14), rng.uniform(0, 8))
    return quiet_start(x)


def wind(rng):
    n = 10 * RATE
    x = 0.8 * noise(rng, n, 80, 500, 0.8) * (0.35 + 0.65 * swell(rng, n, 0.4))
    for low, high in ((350, 520), (600, 850)):  # two faint whistles that come and go
        x += 0.3 * noise(rng, n, low, high) * swell(rng, n, 0.35) ** 3
    return quiet_start(x)


def night_drone(rng):
    n = 8 * RATE
    t = np.arange(n) / RATE
    x = 0.15 * noise(rng, n, 60, 300, 0.7)
    for f, a in ((55, 1.0), (82.5, 0.5), (110.25, 0.35), (164.75, 0.15), (220.5, 0.08)):
        # two tones a fraction apart beat slowly against each other
        pair = np.sin(2 * np.pi * wrap(n, f) * t) + 0.6 * np.sin(2 * np.pi * wrap(n, f + 0.25) * t)
        x += a * pair * (0.7 + 0.3 * swell(rng, n, 0.3))
    return quiet_start(x)


def heartbeat(rng):
    x = np.zeros(6 * RATE)
    for beat in range(6):  # 60 beats a minute
        for offset, pitch, loud in ((0.0, 52, 1.0), (0.3, 66, 0.7)):
            t = times(0.25)
            thud = np.sin(2 * np.pi * (pitch * t + 0.6 * (1 - np.exp(-t / 0.03)))) * np.exp(-t / 0.055)
            # the overtone lets small speakers, which can't do 50 Hz, still be heard
            thud += 0.3 * np.sin(2 * np.pi * pitch * 2.5 * t) * np.exp(-t / 0.03)
            add(x, fade(thud, 0.012, 0.05) * loud, 0.1 + beat + offset)
    return x


def campfire(rng):
    n = 9 * RATE
    x = 0.12 * noise(rng, n, 50, 400, 0.8) * (0.6 + 0.4 * swell(rng, n, 3))
    x += 0.015 * noise(rng, n, 1500, 8000)
    for _ in range(260):  # crackles, mostly small with the odd big snap
        length = rng.uniform(0.004, 0.02)
        m = round(length * RATE)
        crack = noise(rng, m, 800, 9000) * np.exp(-times(length) / (length / 5))
        add(x, fade(crack, 0.0005, 0.002) * 0.6 * rng.random() ** 3, rng.uniform(0, 9))
    return quiet_start(x)


# ---- one-shots ----------------------------------------------------------------------------------------------

def bell(rng):
    base = 523.25
    parts = [(base * r, a, d) for r, a, d in ((0.5, 0.3, 1.6), (1, 1, 1.3), (1.19, 0.5, 1.0), (1.56, 0.3, 0.8),
                                             (2, 0.5, 0.7), (2.66, 0.25, 0.5), (3.01, 0.2, 0.4), (4.1, 0.12, 0.25))]
    return fade(ring(4.0, parts), 0.001, 0.4)


def knocks(rng, at, pitch):
    x = np.zeros(round((at[-1] + 0.6) * RATE))
    for start in at:
        p = pitch * rng.uniform(0.96, 1.04)
        hit = ring(0.3, [(p, 1, 0.05), (p * 2.3, 0.5, 0.03), (p * 3.9, 0.25, 0.015)])
        hit += 0.6 * noise(rng, len(hit), 200, 3000, 0.5) * np.exp(-times(0.3) / 0.008)
        add(x, fade(hit, 0.001, 0.05) * rng.uniform(0.75, 1), 0.02 + start)
    return fade(x)


def thunder(rng):
    n = 6 * RATE
    t = times(6)
    # rumble that rolls: a random swell on top of a slow die-away
    x = noise(rng, n, 25, 220, 1.0) * np.exp(-t / 2.2) * (0.3 + 0.7 * swell(rng, n, 5)) * np.minimum(1, t / 0.08)
    x += 0.5 * noise(rng, n, 100, 900, 0.7) * np.exp(-t / 1.0) * swell(rng, n, 9) ** 2
    for at, loud in ((0.02, 0.7), (0.13, 0.5), (0.31, 0.35)):  # the crack
        crack = noise(rng, round(0.25 * RATE), 300, 7000, 0.3) * np.exp(-times(0.25) / 0.05)
        add(x, fade(crack, 0.002, 0.03) * loud, at)
    return fade(x, 0.003, 1.2)


def beep(rng):
    t = times(0.4)
    return fade(np.sin(2 * np.pi * 880 * t) + 0.2 * np.sin(2 * np.pi * 1760 * t), 0.008, 0.06)


def airhorn(rng):
    x = []
    for seconds in (0.25, 0.25, 1.2):  # two short blasts and a long one
        t = times(seconds)
        blast = np.zeros(len(t))
        for base in (370, 466):
            phase = base * (t - 0.004 * np.exp(-t / 0.04))  # the pitch scoops up as the horn gets going
            blast += sum(np.sin(2 * np.pi * h * phase) / h ** 0.7 for h in range(1, 13))
        x += [fade(np.tanh(1.5 * blast / np.abs(blast).max()), 0.012, 0.07), np.zeros(round(0.09 * RATE))]
    return np.concatenate(x)


def countdown(rng):
    """A tick each second, a higher one for the last ten, and a gong at exactly 30.0 s."""
    x = np.zeros(33 * RATE)
    for second in range(30):
        last = second >= 20
        pitch = 1500 if last else 900
        tick = fade(ring(0.09, [(pitch, 1, 0.018), (pitch * 2.7, 0.3, 0.006)], 0.001), 0.001, 0.02)
        add(x, tick * (0.45 if last else 0.22), second)
    gong = ring(3.0, [(f, a, d) for f, a, d in ((98, 1, 1.4), (147, 0.6, 1.1), (203, 0.5, 0.9), (263, 0.35, 0.7),
                                                (341, 0.3, 0.6), (452, 0.2, 0.4), (617, 0.12, 0.25))], 0.004)
    add(x, fade(gong, 0.001, 0.8) * 0.5, 30.0)
    return x


# ---- music --------------------------------------------------------------------------------------------------

def freq(midi):
    return 440 * 2 ** ((midi - 69) / 12)


def note(midi, seconds, attack, decay, release, harmonics):
    t = times(seconds)
    x = sum(a * np.sin(2 * np.pi * freq(midi) * h * t) for h, a in enumerate(harmonics, 1))
    return fade(x * np.exp(-t / decay), attack, release)


def music_calm(rng):
    """Slow chords and a soft rising and falling pattern: C, A minor, F, G at 72 beats a minute."""
    beat = 60 / 72
    x = np.zeros(round(16 * beat * RATE))
    chords = ((48, 64, 67, 71), (45, 64, 67, 72), (41, 64, 65, 69), (43, 62, 67, 71))
    for bar, (bass, *upper) in enumerate(chords):
        start = bar * 4 * beat
        for midi in upper:  # pads overlap into the next bar so the chords melt together
            add(x, 0.12 * note(midi, 4 * beat + 0.8, 0.6, 8, 0.9, (1, 0.25, 0.08)), start)
        add(x, 0.35 * note(bass, 4 * beat, 0.05, 2.5, 0.4, (1, 0.3)), start)
        a, b, c = (m + 12 for m in upper)
        for i, midi in enumerate((a, b, c, b, a + 12, c, b, c)):
            add(x, 0.16 * note(midi, 1.4, 0.008, 0.4, 0.2, (1, 0.2, 0.05)), start + i * beat / 2)
    return quiet_start(x, within=0.02)


def music_tense(rng):
    """A restless low pulse with a high uneasy note, in D minor at 128 beats a minute."""
    beat = 60 / 128
    x = np.zeros(round(32 * beat * RATE))
    for bar, shift in enumerate((0, 0, 1, 0, 0, 3, 1, -2)):
        start = bar * 4 * beat
        for i, step in enumerate((0, 0, 12, 0, 0, 10, 0, 13)):
            add(x, 0.3 * note(38 + shift + step, beat / 2, 0.006, 0.14, 0.04, (1, 0.6, 0.4, 0.25, 0.15)),
                start + i * beat / 2)
        for i in range(4):  # a drum like a heartbeat under it all
            t = times(0.2)
            kick = np.sin(2 * np.pi * (50 * t + 2 * (1 - np.exp(-t / 0.025)))) * np.exp(-t / 0.06)
            add(x, 0.45 * fade(kick, 0.002, 0.04), start + i * beat)
        for midi in (62 + shift, 65 + shift, 68 + shift):
            add(x, 0.05 * note(midi, 4 * beat + 0.3, 0.8, 6, 0.3, (1, 0.4, 0.2)), start)
        if bar % 2:
            add(x, 0.09 * note(81 + shift, 2 * beat, 0.2, 1.5, 0.3, (1, 0.15)), start + 2 * beat)
    return quiet_start(x, within=0.02)


SOUNDS = {
    "rain": rain, "wind": wind, "night-drone": night_drone, "heartbeat-loop": heartbeat, "campfire": campfire,
    "bell": bell,
    "door-knock-1": lambda rng: knocks(rng, (0, 0.22, 0.44), 140),
    "door-knock-2": lambda rng: knocks(rng, (0, 0.34), 170),
    "door-knock-3": lambda rng: knocks(rng, (0, 0.15, 0.30, 0.62), 120),
    "thunder": thunder, "beep": beep, "airhorn": airhorn, "countdown": countdown,
    "music-calm": music_calm, "music-tense": music_tense,
}


def save(name, x):
    data = np.round(x * (PEAK / np.abs(x).max()) * 32767).astype("<i2")
    with wave.open(str(OUT / f"{name}.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(data.tobytes())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, make in SOUNDS.items():
        # a seed per sound, so changing one doesn't change the others
        save(name, make(np.random.default_rng(zlib.crc32(name.encode()))))
    print(f"Made {len(SOUNDS)} sounds.")


if __name__ == "__main__":
    main()
