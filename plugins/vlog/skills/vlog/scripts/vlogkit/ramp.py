"""One unbroken take whose speed glides up and down. Better than chopping a ride or a walk into pieces."""
import numpy as np

from .core import VlogError, key, read_frames, single, write_frames


def speeds(length, seconds, fps, ease=.7):
    """Speed for every output frame: starts and ends at normal speed and covers `length` seconds in `seconds`."""
    n = max(2, round(seconds * fps))
    t = (np.arange(n) + .5) / fps
    s = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
    r = min(ease, seconds * .45)
    a, b = s(t / r), s((seconds - t) / r)
    base, w = (1 - a) + (1 - b), 1 - (1 - a) - (1 - b)
    top = (length * fps - base.sum()) / w.sum()
    return base + top * w, float(top)


@single
def take(p, r, parts, name="sun"):
    """parts = [(from, to, seconds on screen), ...] that follow each other. Returns one file and the frames of each part."""
    from .look import apply_grade
    for a, b in zip(parts, parts[1:]):
        if abs(a[1] - b[0]) > .05:
            raise VlogError(f"ramp: parts must touch, {a[1]} is not {b[0]}")
    V, N = [], []
    for a, b, sec in parts:
        if b <= a or sec <= 0:
            raise VlogError(f"ramp: bad part {(a, b, sec)}")
        n = p.frames(sec)
        v = np.full(n, (b - a) * p.fps / n) if abs((b - a) - sec) < .1 else speeds(b - a, n / p.fps, p.fps)[0]
        if v.min() <= 0:
            raise VlogError(f"ramp: {b - a:.1f}s cannot be shown in {sec}s with a smooth change of speed")
        V.append(v)
        N.append(n)
    out = p.cache / f"ramp_{key(r['file'], parts, name, p.W, 1)}.mp4"
    if out.exists():
        return out, N
    start, total, rate = parts[0][0], parts[-1][1] - parts[0][0], min(60.0, max(p.fps, r["fps"]))
    src = read_frames(r["file"], p.W, p.H, round(total * rate) + 4, start, f"fps={rate},scale={p.W}:{p.H}:force_original_aspect_ratio=increase,crop={p.W}:{p.H}")

    def pictures():
        cur, j, pos = None, -1, 0.0
        for v in np.concatenate(V):
            lo, pos = pos * rate, pos + v / p.fps
            hi = lo + (pos * rate - lo) * (.65 if v > 1.4 else 0)      # fast parts get a real shutter's blur
            want = {int(q) for q in np.linspace(int(lo), max(int(lo), int(hi)), 12)}
            acc, n = None, 0
            while j < max(want):
                x = next(src, None)
                if x is None:
                    break
                j, cur = j + 1, x
                if j in want:
                    acc, n = (x.astype(np.uint16) if acc is None else acc + x), n + 1
            if cur is None:
                raise RuntimeError(f"{r['id']}: no pictures at {start}")
            yield (acc // n).astype(np.uint8) if n > 1 else cur

    return apply_grade(p, write_frames(out.with_suffix(".raw.mp4"), pictures(), p.W, p.H, p.fr), name, out), N
