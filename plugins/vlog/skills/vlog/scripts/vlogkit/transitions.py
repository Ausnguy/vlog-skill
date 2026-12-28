"""Transitions that feel like one camera. Each gets 2h frames of the outgoing shot (A) and 2h of the incoming one (B),
centred on the cut, so both pictures keep moving underneath. No bounce, no zoom kick, no shake: those make people sick."""
import cv2
import numpy as np

KINDS = ("dissolve", "glide:left", "glide:right", "glide:up", "glide:down", "dive", "melt", "letters")

smooth = lambda x: x * x * (3 - 2 * x)
quint = lambda x: x ** 3 * (x * (6 * x - 15) + 10)       # starts and ends at zero speed
clip01 = lambda x: min(1.0, max(0.0, x))


def warp(f, z=1.0, dx=0.0, dy=0.0):
    h, w = f.shape[:2]
    M = np.array([[z, 0, w / 2 * (1 - z) + dx * w], [0, z, h / 2 * (1 - z) + dy * h]], np.float32)
    return cv2.warpAffine(f, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def mix(a, b, m):
    if np.isscalar(m):
        return cv2.addWeighted(a, 1 - m, b, m, 0)
    return (a.astype(np.float32) * (1 - m) + b.astype(np.float32) * m).astype(np.uint8)


def blur_line(f, k, axis):
    k = int(k) | 1
    return f if k < 3 else cv2.blur(f, (k, 1) if axis == 0 else (1, k))


def blur_zoom(f, z, s, n=15):
    if abs(s) < .004:
        return warp(f, z)
    q = cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
    a = sum(warp(q, z * (1 + s * (i / (n - 1) - .5))).astype(np.float32) for i in range(n)) / n
    return cv2.resize(a.astype(np.uint8), (f.shape[1], f.shape[0]), interpolation=cv2.INTER_LINEAR)


def compose(kind, A, B, letters=None):
    """letters: mask (0-255) of a title's lettering without the people in front of it, for 'letters'."""
    k, _, arg = kind.partition(":")
    N, (H, W) = len(A), A[0].shape[:2]
    out = []
    if k == "melt":                       # bright areas (snow, sky) give way first
        l = cv2.cvtColor(A[N // 2], cv2.COLOR_RGB2GRAY)
        l = cv2.GaussianBlur(cv2.resize(l, (W // 4, H // 4), interpolation=cv2.INTER_AREA), (0, 0), max(1, H / 160)).ravel()
        s = np.sort(l[::7])
        field = cv2.resize((1 - np.interp(l, s, np.linspace(0, 1, len(s)))).reshape(H // 4, W // 4).astype(np.float32), (W, H))
    if k == "letters":
        if letters is None:
            raise ValueError("'letters' only works after a title")
        L = cv2.resize(letters, (W, H)).astype(np.float32) / 255
        dist = cv2.distanceTransform((L > .6).astype(np.uint8), cv2.DIST_L2, 5)
        py, px = np.unravel_index(int(np.argmax(dist)), dist.shape)
        rad = max(2.0, float(dist.max()))
    for i in range(N):
        x = (i + .5) / N
        a, b = A[i], B[i]
        if k == "dissolve":
            f = mix(a, b, smooth(x))
        elif k == "glide":                # both shots slide the same way and trade places at full speed
            d = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[arg or "left"]
            p, v = quint(x), quint(clip01(x + .5 / N)) - quint(clip01(x - .5 / N))
            D, axis = .30, 0 if d[0] else 1
            L_, m = (W if axis == 0 else H), smooth(clip01((x - .34) / .32))
            mv = lambda q, s: blur_line(warp(q, 1 + .16 * np.sin(np.pi * x), d[0] * s, d[1] * s), v * D * L_ * .9, axis)
            f = mv(a, D * p) if m == 0 else mv(b, D * (p - 1)) if m == 1 else mix(mv(a, D * p), mv(b, D * (p - 1)), m)
        elif k == "dive":                 # the camera keeps going forward, out of one shot and into the next
            p, v = quint(x), quint(clip01(x + .5 / N)) - quint(clip01(x - .5 / N))
            K, m = .34, smooth(clip01((x - .36) / .28))
            za, zb = float(np.exp(K * p)), float(np.exp(K * (p - 1)))
            f = blur_zoom(a, za, v * K * .9) if m == 0 else blur_zoom(b, zb, v * K * .9) if m == 1 else mix(blur_zoom(a, za, v * K * .9), blur_zoom(b, zb, v * K * .9), m)
        elif k == "melt":
            c = -.45 + 1.9 * smooth(x)
            m = np.clip((c - field) / .42, 0, 1)
            f = mix(warp(a, 1 + .05 * x), warp(b, 1.05 - .05 * x), (m * m * (3 - 2 * m))[..., None])
        elif k == "letters":              # through the lettering into the next shot
            e = max(0.0, (x - .22) / .78)
            z = float(np.exp(np.log(np.hypot(W, H) * .62 / rad) * e ** 2.1))
            t = smooth(e)
            M = np.array([[z, 0, px + (W / 2 - px) * t - z * px], [0, z, py + (H / 2 - py) * t - z * py]], np.float32)
            lm = cv2.warpAffine(L, M, (W, H), flags=cv2.INTER_CUBIC)
            lm = np.clip((lm - .5) * max(1, min(z, 9)) + .5, 0, 1) if z > 1.2 else np.clip(lm, 0, 1)
            aa = cv2.warpAffine(a if x < .5 else A[N // 2 - 1], M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
            f = mix(aa, warp(b, 1.12 - .12 * smooth(x)), (lm * smooth(min(1, x / .24)))[..., None])
        else:
            raise ValueError(f"Unknown transition '{kind}'. Use one of: {', '.join(KINDS)}")
        out.append(f)
    return out
