"""Colour looks and steady shots."""
import math

import cv2
import numpy as np

from .core import has_filter, key, read_frames, single, write_frames

# one look per place or mood, kept for the whole scene. Skin stays believable in all of them.
GRADES = {
    "none": "",
    "cold": "curves=m='0/0 0.1/0.085 0.3/0.315 0.55/0.625 0.8/0.875 1/1',eq=saturation=.86,colorbalance=rs=-.055:gs=-.005:bs=.085:rm=-.03:bm=.04:rh=-.015:bh=.03,vignette=PI/5.6",
    "storm": "curves=m='0/0 0.10/0.11 0.35/0.40 0.6/0.68 0.85/0.92 1/1',eq=saturation=.56,colorbalance=rs=-.05:bs=.10:rm=-.035:bm=.055:bh=.03,vignette=PI/6.5",
    "sun": "curves=m='0/0 0.12/0.095 0.5/0.53 0.82/0.87 1/1',eq=saturation=.80,colorbalance=rs=.01:bs=.01:rm=.02:rh=.05:gh=-.02:bh=-.02,vignette=PI/6",
    "warm": "curves=m='0/0.01 0.12/0.125 0.5/0.54 0.82/0.88 1/1',eq=saturation=.92,colorbalance=rs=.04:bs=-.05:rm=.07:gm=.01:bm=-.07:rh=.07:bh=-.08,vignette=PI/4.8",
    "city": "curves=m='0/0 0.12/0.09 0.5/0.52 0.82/0.87 1/1',eq=saturation=.94,colorbalance=rs=-.04:bs=.06:rm=.015:bm=-.01:rh=.035:bh=-.03,vignette=PI/6",
    "night": "eq=saturation=.80:contrast=.96,colorbalance=rm=.03:gm=-.03:rh=.02,hqdn3d=8:6:10:9",
    "indoor": "curves=m='0/0.01 0.12/0.13 0.5/0.55 0.82/0.89 1/1',eq=saturation=.88,colorbalance=rm=.02:gm=-.04:bm=.04,vignette=PI/7",
}


def grade(name):
    return GRADES[name] if name in GRADES else name       # a raw ffmpeg filter string works too


def tonemap():
    """HDR phone footage looks grey and flat without this."""
    if has_filter("zscale"):
        return "zscale=t=linear:npl=203,format=gbrpf32le,tonemap=hable:desat=0,zscale=p=bt709:t=bt709:m=bt709:r=tv,format=yuv420p"
    return "eq=contrast=1.15:saturation=1.25"


@single
def steady(p, path, start, frames, speed=1.0, zoom=(1.08, 1.14), at=(.5, .5), name="cold", lock=1):
    """A slow, locked shot for scenery: hand shake is replaced by one smooth curve, slow motion gets real
    in-between pictures, and a gentle push-in runs through it. lock=1 straight path, 3 to 5 keeps more of a wanted move."""
    out = p.cache / f"steady_{key(str(path), start, frames, speed, zoom, at, name, lock, p.W, 1)}.mp4"
    if out.exists():
        return out
    k = 1 if p.draft else 1.25
    w, h = round(p.W * k / 2) * 2, round(p.H * k / 2) * 2
    n = math.ceil(frames * speed) + 2
    F = list(read_frames(path, w, h, n, start, f"fps={p.fr},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"))
    if len(F) < 3:
        raise RuntimeError(f"steady: no pictures in {path} at {start}")
    n = len(F)
    q = max(1, round(w / 800))
    small = lambda x: cv2.cvtColor(cv2.resize(x, (w // q, h // q), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    G, A, P = [small(x) for x in F], np.eye(3), np.zeros((n, 4))
    for i in range(1, n):
        pt, m = cv2.goodFeaturesToTrack(G[i - 1], 900, .008, 9), None
        if pt is not None and len(pt) > 12:
            to, s, _ = cv2.calcOpticalFlowPyrLK(G[i - 1], G[i], pt, None, winSize=(25, 25), maxLevel=4)
            ok = s.ravel() == 1
            if ok.sum() > 12:
                m, _ = cv2.estimateAffinePartial2D(pt[ok], to[ok], ransacReprojThreshold=1.2, maxIters=3000, confidence=.999)
        A = (np.vstack([m, [0, 0, 1]]) if m is not None else np.eye(3)) @ A
        P[i] = A[0, 2] * q, A[1, 2] * q, math.atan2(A[1, 0], A[0, 0]), math.log(math.hypot(A[0, 0], A[1, 0]))
    t = np.linspace(-1, 1, n)
    Q = np.stack([np.polyval(np.polyfit(t, P[:, j], min(lock, n - 1)), t) for j in range(4)], 1)

    def mat(v):
        s = math.exp(v[3])
        return np.array([[s * math.cos(v[2]), -s * math.sin(v[2]), v[0]], [s * math.sin(v[2]), s * math.cos(v[2]), v[1]], [0, 0, 1]])

    store = {}

    def st(i):
        i = min(n - 1, i)
        if i not in store:
            store[i] = cv2.warpAffine(F[i], (mat(Q[i]) @ np.linalg.inv(mat(P[i])))[:2], (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
            for o in [o for o in store if o < i - 2]:
                del store[o]
        return store[i]

    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    def frames_out():
        flow, fi = None, -1
        for j in range(frames):
            u = j * speed
            i, r = int(u), u - int(u)
            x = st(i)
            if r > .02 and i + 1 < n:
                y = st(i + 1)
                if fi != i:
                    flow, fi = cv2.resize(cv2.GaussianBlur(dis.calc(small(x), small(y), None), (0, 0), 3), (w, h)) * q, i
                a = cv2.remap(x, xx - flow[..., 0] * r, yy - flow[..., 1] * r, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
                b = cv2.remap(y, xx + flow[..., 0] * (1 - r), yy + flow[..., 1] * (1 - r), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
                x = cv2.addWeighted(a, 1 - r, b, r, 0)
            z = zoom[0] * (zoom[1] / zoom[0]) ** (j / max(1, frames - 1)) * p.W / w
            X = min(max(at[0] * w, p.W / 2 / z), w - p.W / 2 / z)
            Y = min(max(at[1] * h, p.H / 2 / z), h - p.H / 2 / z)
            yield cv2.warpAffine(x, np.array([[z, 0, p.W / 2 - X * z], [0, z, p.H / 2 - Y * z]]), (p.W, p.H), flags=cv2.INTER_AREA if z < 1 else cv2.INTER_CUBIC)

    return apply_grade(p, write_frames(out.with_suffix(".raw.mp4"), frames_out(), p.W, p.H, p.fr), name, out)


def apply_grade(p, src, name, out):
    from .core import COLOR, encoder, run
    g = grade(name)
    tmp = out.with_name(out.stem + ".tmp.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", (g + "," if g else "") + "format=yuv420p"] + encoder("part") + COLOR + ["-an", tmp])
    tmp.replace(out)
    src.unlink()
    return out
