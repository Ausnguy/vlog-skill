"""360 footage filmed again as if with a normal camera: level horizon, no fisheye, slow moves between chosen views.
Works on .insv files that hold the two lenses as two square video streams (Insta360 X series)."""
import math
import subprocess

import cv2
import numpy as np

from .core import VlogError, key, run, single, write_frames
from .transitions import clip01, quint

LENS = 200.0            # each lens sees a little more than half of the world


def _dirs(w, h, fov):
    k = math.tan(math.radians(fov / 2))
    x, y = np.meshgrid((np.arange(w) + .5) / w * 2 - 1, (np.arange(h) + .5) / h * 2 - 1)
    x, y = x * k, y * k * h / w
    r2 = x * x + y * y
    s = 1 / (1 + .06 * r2)                     # takes the stretch out of the corners of a wide view
    d = np.stack([x * s, y * s, np.ones_like(x)], -1)
    return (d / np.linalg.norm(d, axis=-1, keepdims=True)).astype(np.float32)


def _turn(yaw, pitch):
    a, b = math.radians(yaw), math.radians(pitch)
    Y = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    X = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])
    return (Y @ X).astype(np.float32)


def _look(front, back, yaw, pitch, fov, w, h):
    d = _dirs(w, h, fov) @ _turn(yaw + 180, pitch).T
    n = front.shape[0]

    def lens(img, x, y, z):
        th = np.arccos(np.clip(z, -1, 1))
        r = th / math.radians(LENS / 2) * .5
        m = np.sqrt(x * x + y * y) + 1e-6
        return cv2.remap(img, (.5 + x / m * r) * n - .5, (.5 + y / m * r) * n - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    x, y, z = d[..., 0], d[..., 1], d[..., 2]
    t = np.clip((z + .06) / .12, 0, 1)
    t = t * t * (3 - 2 * t)
    if t.min() == 1:
        return lens(front, x, y, z)
    if t.max() == 0:
        return lens(back, -x, y, -z)
    t = t[..., None]
    return (lens(front, x, y, z) * t + lens(back, -x, y, -z) * (1 - t)).astype(np.uint8)


def _check(r):
    if r.get("streams") != 2:
        raise VlogError(f"{r['id']}: this 360 file does not hold two lens streams. Export it from the camera's app as a normal video first.")


def still(p, r, t, view, w, h):
    from PIL import Image
    _check(r)
    n = 1440
    b = run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", r["file"], "-filter_complex", f"[0:v:0]scale={n}:{n},format=rgb24[a];[0:v:1]scale={n}:{n},format=rgb24[b];[a][b]vstack", "-frames:v", "1", "-f", "rawvideo", "-"])
    a = np.frombuffer(b, np.uint8).reshape(2 * n, n, 3)
    return Image.fromarray(_look(a[:n], a[n:], *view, w, h))


def _drift(r, start, seconds, speed, n, fr):
    """How far the camera turned left or right, so the view can stay on the same thing."""
    b = run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{seconds + .3:.3f}", "-i", r["file"], "-filter_complex",
             f"[0:v:0]scale=640:640[a];[0:v:1]scale=640:640[b];[a][b]hstack,setpts=(PTS-STARTPTS)/{speed},fps={fr},v360=dfisheye:e:ih_fov={LENS}:iv_fov={LENS}:w=1200:h=600,format=gray",
             "-frames:v", str(n), "-f", "rawvideo", "-"])
    G = np.frombuffer(b, np.uint8).reshape(-1, 600, 1200)
    out = [0.0]
    wrap = lambda g: np.hstack([g[:, -120:], g, g[:, :120]])
    mask = np.zeros((600, 1440), np.uint8)
    mask[150:350] = 255                          # the far scenery: not the ground, not the sky, not the hand
    win = cv2.createHanningWindow((1440, 200), cv2.CV_32F)
    for a, b in zip(G, G[1:]):
        a, b = wrap(a), wrap(b)
        d = cv2.phaseCorrelate(a[150:350].astype(np.float32), b[150:350].astype(np.float32), win)[0][0]
        pt = cv2.goodFeaturesToTrack(a, 500, .01, 8, mask=mask)
        if pt is not None:
            q, s, _ = cv2.calcOpticalFlowPyrLK(a, b, pt, (pt + np.array([[d, 0]], np.float32)).astype(np.float32), winSize=(31, 31), maxLevel=4, flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
            e = (q - pt)[s[:, 0] == 1][:, 0, 0]
            if len(e) > 15:
                d = float(np.median(e))
        out.append(out[-1] + d * .3)             # 1200 columns for 360 degrees
    return out + [out[-1]] * max(0, n - len(out))


@single
def shot(p, r, start, frames, views, speed=1.0, name="cold", hold=True):
    """views = [(0..1 position in the shot, yaw, pitch, field of view), ...]. Find them with: python vlog.py look360."""
    from .look import apply_grade
    _check(r)
    views = [(0.0, *views)] if not isinstance(views[0], (list, tuple)) else [tuple(v) for v in views]
    if len(views) == 1:
        views = [views[0], (1.0, *views[0][1:])]
    out = p.cache / f"v360_{key(r['file'], start, frames, views, speed, name, hold, p.W, 1)}.mp4"
    if out.exists():
        return out
    n = 1200 if p.draft else 2880
    sec = frames / p.fps * speed
    turn = _drift(r, start, sec, speed, frames, p.fr) if hold else [0.0] * frames
    f = lambda i, o: f"[0:v:{i}]setpts=(PTS-STARTPTS)/{speed},fps={p.fr},scale={n}:{n}:in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24[{o}]"
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{sec + .3:.3f}", "-i", r["file"], "-filter_complex", f(0, "a") + ";" + f(1, "b") + ";[a][b]vstack", "-frames:v", str(frames), "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def pictures():
        last, size = None, 2 * n * n * 3
        for i in range(frames):
            b = dec.stdout.read(size)
            if len(b) == size:
                last = np.frombuffer(b, np.uint8).reshape(2 * n, n, 3)
            if last is None:
                raise RuntimeError(f"{r['id']}: no pictures at {start}")
            s = i / max(1, frames - 1)
            a, c = next(((u, v) for u, v in zip(views, views[1:]) if s <= v[0]), (views[-2], views[-1]))
            q = quint(clip01((s - a[0]) / max(1e-6, c[0] - a[0])))
            yaw, pitch, fov = (a[j] + (c[j] - a[j]) * q for j in (1, 2, 3))
            yield _look(last[:n], last[n:], yaw + turn[i], pitch, fov, p.W, p.H)

    try:
        raw = write_frames(out.with_suffix(".raw.mp4"), pictures(), p.W, p.H, p.fr)
    finally:
        dec.kill()
    return apply_grade(p, raw, name, out)
