"""The soundtrack. Voices are levelled, places bleed into each other, and the song never stops, sinks away or fights the talk."""
import subprocess

import numpy as np

from .core import VlogError, key, parallel, read_audio, say

SR = 48000
EDGE = .30              # spare seconds of sound on both sides of a shot
db = lambda x: 10 ** (np.asarray(x) / 20)
rms = lambda x, w: np.sqrt((x[:len(x) // w * w].reshape(-1, w, x.shape[1]) ** 2).mean((1, 2)) + 1e-10)
hann = lambda n: np.hanning(n) / np.hanning(n).sum()


def _atempo(sp):
    f = ""
    while sp > 2:
        f, sp = f + "atempo=2,", sp / 2
    while sp < .5:
        f, sp = f + "atempo=.5,", sp * 2
    return f + (f"atempo={sp:.4f}," if abs(sp - 1) > 1e-3 else "")


def _sound(p, s):
    a = s["audio"]
    if not a or not a.get("gain", 1):
        return None
    r = p.clip(a["clip"])
    if not r["audio"]:
        return None
    sp, sec = a.get("speed", 1.0), s["n"] / p.fps
    if sp > 8:                                    # sound of a time-lapse is only noise
        return None
    n = round((sec + 2 * EDGE) * SR)
    start = a["t"] - EDGE * sp
    pad = max(0.0, -start) / sp
    f = p.work / "audio" / f"{key(r['file'], round(start, 3), n, sp, 1)}.npy"
    if f.exists():
        return np.load(f).astype(np.float32) / 32767
    x = read_audio(r["file"], SR, 2, max(0, start), (sec + 2 * EDGE) * sp + .1, f"{_atempo(sp)}highpass=f=75,afftdn=nr=8:nf=-38")
    x = np.pad(x, ((round(pad * SR), 0), (0, 0)))[:n]
    x = np.pad(x, ((0, n - len(x)), (0, 0)))
    np.save(f, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    return x


def _level(x, talk, fixed=None):
    """Bring a shot to a steady loudness, then catch shouts and bangs softly."""
    e = rms(x, SR // 10)
    g = fixed or float(np.clip(db(-19 if talk else -27) / np.percentile(e, 85 if talk else 70), db(-20), db(18 if talk else 12)))
    x = x * g
    b = SR // 200
    pk = np.abs(x).max(1)
    env = pk[:len(pk) // b * b].reshape(-1, b).max(1)
    env = np.max([np.roll(env, i) for i in range(-2, 7)], axis=0)
    gr = np.repeat(np.minimum(1, (.5 / np.maximum(env, 1e-6)) ** .7), b)
    gr = np.convolve(np.pad(gr, (120, 120 + len(x) - len(gr)), mode="edge"), np.ones(241) / 241, "valid")
    return x * gr[:, None].astype(np.float32), g


def _talk_curve(e, seconds):
    """0 to 1, 100 times a second: how much the song should step back."""
    n = int(seconds * 100) + 2
    t = np.zeros(n, np.float32)
    for a, b in e.talk:
        t[max(0, int((a - .18) * 100)):max(0, int((b + .38) * 100))] = 1
    on = np.where(t > .5)[0]
    for a, b in zip(on, on[1:]):                  # short pauses stay down: a song that swells between sentences sounds broken
        if 1 < b - a <= 480:
            t[a:b] = .85
    return np.convolve(np.pad(t, 65, mode="edge"), hann(131), "valid")


def _music(e, n, talk):
    from scipy.signal import butter, sosfiltfilt
    y = np.zeros((n, 2), np.float32)
    for c in e.cues:
        t0, t1 = max(0.0, c["t0"]), min(n / SR, c["t1"] if c["t1"] is not None else n / SR)
        off = c["off"] + t0 - c["t0"]
        if t1 - t0 < .1:
            continue
        x = read_audio(c["file"], SR, 2, max(0, off), t1 - t0 + .1)
        if off < 0:
            x = np.pad(x, ((int(-off * SR), 0), (0, 0)))
        i0 = int(t0 * SR)
        x = x[:min(n - i0, int((t1 - t0) * SR))].copy()
        m, w = len(x), SR // 10
        if m < SR // 2:
            continue
        tt = np.arange(m) / SR
        if tt[-1] < t1 - t0 - .5:
            say(f"  {c['song']} is over {t1 - t0 - tt[-1]:.1f}s before the chapter ends")
        lv = rms(x, w)
        ref = np.percentile(lv[lv > 1e-4], 80) if (lv > 1e-4).any() else 1.0
        slow = np.sqrt(np.convolve(np.pad(lv ** 2, 16, mode="edge"), hann(33), "valid"))
        up = np.clip(20 * np.log10(ref / np.maximum(slow, 1e-5)) - 2, -2, 15)              # a quiet passage is lifted, so the song never vanishes
        up = np.convolve(np.pad(up, 10, mode="edge"), hann(21), "valid")
        h = np.interp((i0 + np.arange(m)) / SR * 100, np.arange(len(talk)), talk)
        gain = db(c["gain"] - c["duck"] * h + np.interp(np.arange(m) / w, np.arange(len(up)) + .5, up)) * db(-17) / ref
        if c["fi"] > 0:
            gain *= np.clip(tt / c["fi"], 0, 1)
        if c["fo"] > 0:
            gain *= np.clip((m / SR - tt) / c["fo"], 0, 1)
        mid = sosfiltfilt(butter(2, [280, 4200], "band", fs=SR, output="sos"), x, axis=0).astype(np.float32)
        x -= mid * (1 - db(-3.5 * h))[:, None].astype(np.float32)                         # room for voices
        y[i0:i0 + m] += x * gain[:, None].astype(np.float32)
    return y


def made_sound(name, secs=2.0):
    """Small effects made from scratch, so nothing in this repo needs a licence."""
    rng, t = np.random.default_rng(7), np.arange(int(secs * SR)) / SR
    from scipy.signal import butter, sosfilt
    noise = rng.normal(0, 1, len(t))
    band = lambda a, b: sosfilt(butter(2, [a, b], "band", fs=SR, output="sos"), noise)
    if name == "ding":
        x = sum(np.sin(2 * np.pi * f * t) * np.exp(-t * d) * a for f, d, a in ((1318.5, 5, 1), (2637, 7, .4), (3951, 10, .15)))
    elif name == "tick":
        x = band(1800, 6000) * np.exp(-t * 90)
    elif name == "thud":
        x = np.sin(2 * np.pi * (45 * t + 40 * (1 - np.exp(-t * 18)) / 18)) * np.exp(-t * 4.5) + .25 * band(60, 700) * np.exp(-t * 14)
    elif name == "rise":
        x = band(300, 5000) * (t / secs) ** 3
    elif name == "buzz":
        x = np.sign(np.sin(2 * np.pi * 116 * t)) * (t < .38) * .6
    elif name == "wind":
        sway = np.interp(t, np.arange(0, secs + 2, .8), rng.uniform(.45, 1, len(np.arange(0, secs + 2, .8))))
        x = (band(90, 700) + .3 * band(700, 2200)) * sway
    else:
        return None
    x = x / (np.abs(x).max() + 1e-9)
    f = min(len(x) // 3, int((.6 if name == "wind" else .004) * SR))
    x[:f] *= np.linspace(0, 1, f)
    x[-f:] *= np.linspace(1, 0, f)
    return np.stack([x, x], 1).astype(np.float32)


def _effect(p, q):
    own = [f for f in (p.root / p.cfg["sfx"]).glob(q["name"] + ".*")] if (p.root / p.cfg["sfx"]).exists() else []
    if own:
        x = read_audio(own[0], SR, 2, af="silenceremove=start_periods=1:start_threshold=-45dB")
        x = x[:int(q.get("secs", 4) * SR)] / (np.abs(x).max() + 1e-9)
    else:
        x = made_sound(q["name"], q.get("secs", 2.0))
        if x is None:
            raise VlogError(f"Unknown sound '{q['name']}': use ding, tick, thud, rise, buzz, wind, or put {q['name']}.wav in the sfx folder")
    base = {"wind": -30, "ding": -15, "tick": -14, "thud": -8, "rise": -18, "buzz": -20}.get(q["name"], -14)
    return x * float(db(base + q["gain"]))


def soundtrack(e):
    p, segs = e.p, e.segs
    n = round(sum(s["n"] for s in segs) / p.fps * SR)
    y = np.zeros((n + SR, 2), np.float32)
    X = parallel(lambda s: _sound(p, s), segs, 8)
    runs = lambda a, b: a["audio"] and b["audio"] and a["audio"]["clip"] == b["audio"]["clip"] and abs(a["audio"]["t"] + a["n"] / p.fps - b["audio"]["t"]) < .06 and a["audio"].get("speed", 1) == b["audio"].get("speed", 1) == 1
    talk = lambda i: 0 <= i < len(segs) and bool(segs[i]["audio"]) and segs[i]["audio"].get("talk")
    pos, g = 0, None
    for i, (s, x) in enumerate(zip(segs, X)):
        sec = s["n"] / p.fps
        if x is not None:
            joined = [i > 0 and runs(segs[i - 1], s), i + 1 < len(segs) and runs(s, segs[i + 1])]
            x, g = _level(x, talk(i), g if joined[0] else None)        # one sentence keeps one level, also across cuts
            x = x * float(s["audio"].get("gain", 1))
            for side in (0, 1):
                j = i - 1 if side == 0 else i + 1
                w = .07 if joined[side] or talk(i) or not 0 <= j < len(segs) else .20 if talk(j) else .28     # voices are cut tight, places melt together
                w = min(w, sec * .45)
                z, f = int((EDGE - w) * SR), int(2 * w * SR)
                c = np.linspace(0, 1, f) if joined[side] else np.sin(np.linspace(0, np.pi / 2, f))
                if side == 0:
                    x[:z] = 0
                    x[z:z + f] *= c[:, None].astype(np.float32)
                else:
                    x[len(x) - z:] = 0
                    x[len(x) - z - f:len(x) - z] *= c[::-1, None].astype(np.float32)
            a = round((pos / p.fps - EDGE) * SR)
            q = max(0, -a)
            m = min(len(x) - q, len(y) - a - q)
            y[a + q:a + q + m] += x[q:q + m]
        pos += s["n"]
    y = y[:n]
    m = _music(e, n, _talk_curve(e, n / SR))
    w = SR // 4
    np.save(p.cache / "music_level.npy", 20 * np.log10(rms(m, w) + 1e-6) if len(m) > w else np.zeros(0))
    y = y + m
    for q in e.fx:
        x, a = _effect(p, q), int(q["t"] * SR)
        x = x[:max(0, n - a)]
        y[a:a + len(x)] += x
    y = np.tanh(y * 1.02)
    f = min(n, int(.04 * SR))
    y[-f:] *= np.linspace(1, 0, f)[:, None]
    now, target = loudness(y), p.cfg["loudness"]
    out = p.cache / "sound.wav"
    # volume plus a true-peak limiter only. ffmpeg's dynamic loudnorm would pump the quiet scenes up and down.
    pr = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-af",
                         f"volume={target + .4 - now if now > -60 else 0:.2f}dB,aresample=192000,alimiter=limit=0.72:level=0:attack=1:release=60,aresample={SR}", str(out)], input=y.astype(np.float32).tobytes(), capture_output=True)
    if pr.returncode:
        raise VlogError("The sound could not be written: " + pr.stderr.decode("utf8", "replace")[-400:])
    return out


def loudness(y):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-af", "ebur128=framelog=quiet", "-f", "null", "-"], input=y.astype(np.float32).tobytes(), capture_output=True).stderr.decode("utf8", "replace")
    v = [float(l.split()[1]) for l in r.splitlines() if l.strip().startswith("I:")]
    return v[-1] if v else -70.0
