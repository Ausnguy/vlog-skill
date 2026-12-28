"""Know a song before cutting to it: tempo, first beat, energy, and places where it drops out."""
import json
from pathlib import Path

import numpy as np

from .core import AUDIO, VlogError, clock, key, parallel, read_audio, say

SR, HOP = 22050, 256
RATE = SR / HOP


def analyse(path, tempo=None):
    from scipy.signal import stft
    y = read_audio(path, SR, 1)
    dur = len(y) / SR
    if dur < 12:
        raise VlogError(f"{Path(path).name} is too short to use as a song")
    fr, _, Z = stft(y, SR, nperseg=1024, noverlap=1024 - HOP, padded=False)
    S = np.abs(Z)
    rise = np.maximum(0, np.diff(np.log1p(200 * S), axis=1))
    k = np.ones(int(RATE)) / int(RATE)
    flat = lambda v: np.maximum(0, v - np.convolve(v, k, "same"))
    full, low = flat(rise.mean(0)), flat(rise[fr < 150].mean(0))
    o = full / (full.std() + 1e-9) + .6 * low / (low.std() + 1e-9)
    n = len(o)
    ac = np.fft.irfft(np.abs(np.fft.rfft(o, 2 * n)) ** 2)[:int(3 * RATE)]
    grid = np.arange(68, 166, .5)
    score = [sum(np.interp(60 / b * RATE * m, np.arange(len(ac)), ac) / m ** .3 for m in (1, 2, 4) if 60 / b * RATE * m < len(ac) - 1)
             * np.exp(-.5 * (np.log2(b / 108) / .9) ** 2) for b in grid]
    score = np.array(score)
    peaks = sorted((i for i in range(1, len(grid) - 1) if score[i] >= score[i - 1] and score[i] >= score[i + 1]), key=lambda i: -score[i])[:6] or [int(np.argmax(score))]
    tries = {round(float(grid[i]) * m, 1) for i in peaks for m in (1, 2 / 3, 3 / 4, 4 / 3, 3 / 2, .5, 2) if 66 <= grid[i] * m <= 172}
    T = np.arange(n) / RATE
    at = lambda v, t: v[np.clip((t * RATE).astype(int)[:, None] + np.arange(-3, 4), 0, n - 1)].max(1)
    best = None
    if tempo:
        tries = {float(tempo)}
    for b in sorted(tries):                       # a wrong tempo falls between the hits; the right one stays on them all song long
        fine = np.arange(b - .9, b + .9, .02)
        C = np.abs(np.exp(-2j * np.pi * np.outer(fine / 60, T)) @ o)
        f = float(fine[int(np.argmax(C))])
        beat = 60 / f
        ph = np.angle((o * np.exp(-2j * np.pi * T * f / 60)).sum()) / (2 * np.pi)
        g = np.arange((-ph % 1) * beat, dur - .05, beat)
        sure = float(at(o, g).mean() / (at(o, g + beat / 2).mean() + 1e-6))
        fit = at(o, g).mean() * min(sure, 2.5) ** .5 * np.exp(-.5 * (np.log2(f / 108) / .8) ** 2)
        if best is None or fit > best[0]:
            best = (fit, beat, g, sure)
    _, beat, g, sure = best
    down = int(np.argmax([at(low, g[j::4]).mean() + .4 * at(o, g[j::4]).mean() for j in range(4)]))
    w = SR // 4
    lv = 20 * np.log10(np.sqrt((y[:len(y) // w * w].reshape(-1, w) ** 2).mean(1)) + 1e-6)
    return {"file": str(Path(path).resolve().as_posix()), "seconds": round(dur, 1), "bpm": round(60 / beat, 2), "beat": round(beat, 5),
            "first": round(float(g[down]), 3), "sure": round(sure, 2), "level": [round(float(x), 1) for x in lv]}


def songs(p):
    """All songs in the songs folder, analysed once and cached."""
    d = p.root / p.cfg["songs"]
    files = [f for f in sorted(d.rglob("*")) if f.suffix.lower() in AUDIO] if d.exists() else []
    store = p.work / "songs.json"
    old = json.loads(store.read_text(encoding="utf8")) if store.exists() else {}
    fixed = p.cfg["tempo"]
    stamp = lambda f: key(f.name, f.stat().st_size, int(f.stat().st_mtime), fixed.get(f.stem), 2)
    new = [f for f in files if old.get(f.stem, {}).get("stamp") != stamp(f)]
    for f, r in zip(new, parallel(lambda f: analyse(f, fixed.get(f.stem)), new, 4)):
        old[f.stem] = {**r, "stamp": stamp(f)}
    old = {k: v for k, v in old.items() if k in {f.stem for f in files}}
    if new or not store.exists():
        store.write_text(json.dumps(old), encoding="utf8")
    return old


def gaps(level, a=0, b=None, depth=9):
    """Drop-outs of the song itself between a and b seconds: under talk these sound like the edit is broken."""
    L = np.array(level[int(a * 4):int(b * 4) if b else None])
    if len(L) < 8:
        return []
    low = L < np.percentile(L, 75) - depth
    out, i = [], 0
    while i < len(L):
        if low[i]:
            j = i
            while j < len(L) and low[j]:
                j += 1
            out.append((round(a + i / 4, 2), round(a + j / 4, 2)))
            i = j
        i += 1
    return out


def steadiest(level, seconds):
    """Start of the stretch of this length with the fewest drop-outs, and how many seconds drop out in it."""
    n = int(seconds * 4)
    if len(level) < n:
        return None
    best = min(range(0, len(level) - n + 1, 2), key=lambda i: (sum(b - a for a, b in gaps(level[i:i + n])), i))
    return best / 4, round(sum(b - a for a, b in gaps(level[best:best + n])), 2)


def report(p, need=60):
    for name, s in songs(p).items():
        L = np.array(s["level"])
        bars = "".join(" .:-=+*#%@"[int(np.clip((x - L.max() + 24) / 2.5, 0, 9))] for x in L[:len(L) // 16 * 16].reshape(-1, 16).mean(1))
        st = steadiest(s["level"], need)
        tip = f"steadiest {need}s starts at {clock(st[0])}, {st[1]}s of drop-outs" if st else f"shorter than {need}s"
        say(f"{name}: {clock(s['seconds'])}, {s['bpm']:.0f} bpm ({'solid beat' if s['sure'] > 1.5 else 'loose beat, check it by ear'}), {tip}\n  |{bars}|  one mark = 4 s")


def fill_gaps(p, name, a, b):
    """Copy of a song where short drop-outs between a and b are filled with the best matching bar of the same song."""
    from scipy.signal import correlate
    s = songs(p).get(name) or fail(name)
    rate = 48000
    x = read_audio(s["file"], rate)
    m, y, bar = x.mean(1), x.copy(), s["beat"] * 4
    done = []
    for g0, g1 in gaps(s["level"], a, b):
        g0, g1 = g0 - .1, g1 + .05
        if g0 < 1.3 or g1 - g0 > bar * 2:
            continue
        pre, post = (int((g0 - 1.2) * rate), int(g0 * rate)), (int(g1 * rate), int((g1 + 1.2) * rate))
        best, r = None, int(.03 * rate)
        for k in [*range(-16, 0), *range(1, 17)]:
            L = round(k * bar * rate)
            if pre[0] + L - r < 0 or post[1] + L + r > len(m):
                continue
            lv = s["level"][int((g0 + k * bar) * 4):int((g1 + k * bar) * 4) + 1]
            if not lv or min(lv) < np.percentile(s["level"], 75) - 7:
                continue
            q = m[pre[0] + L - r:pre[1] + L + r]
            c = correlate(q, m[pre[0]:pre[1]], "valid")
            d = int(np.argmax(c)) - r
            c1 = c.max() / (np.linalg.norm(m[pre[0]:pre[1]]) * np.linalg.norm(q) + 1e-9)
            q2 = m[post[0] + L + d:post[1] + L + d]
            c2 = (q2 * m[post[0]:post[1]]).sum() / (np.linalg.norm(q2) * np.linalg.norm(m[post[0]:post[1]]) + 1e-9)
            if best is None or c1 + c2 > best[0]:
                best = (c1 + c2, L + d)
        if not best or best[0] < 1.1:              # a poor match would sound worse than the gap
            say(f"  {clock(g0)}: no good match, left alone")
            continue
        A, B, f = pre[1], post[0], int(.04 * rate)
        w = np.ones(B - A)
        w[:f], w[-f:] = np.linspace(0, 1, f), np.linspace(1, 0, f)
        y[A:B] = y[A:B] * (1 - w[:, None]) + x[A + best[1]:B + best[1]] * w[:, None]
        done.append(g0)
        say(f"  {clock(g0)}: filled")
    out = p.root / p.cfg["songs"] / f"{name}_filled.wav"
    if done:
        import subprocess
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", "2", "-i", "-", str(out)], input=y.astype(np.float32).tobytes(), check=True)
        say(out)
    return done


def fail(name):
    raise VlogError(f"Song '{name}' was not found in the songs folder")
