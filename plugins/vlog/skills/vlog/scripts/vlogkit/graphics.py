"""Titles, name cards, photo moments and small tags. Quiet by design: things fade and drift, nothing bounces in."""
import hashlib
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .core import VlogError, key, say, single, write_frames
from .media import open_photo

WHITE, INK = (250, 249, 245), (8, 12, 20)
ease = lambda x: (lambda t: t * t * (3 - 2 * t))(min(1.0, max(0.0, x)))
_session = None


@single
def person(p, im, at=(.5, .5), outline=None):
    """Mask (L) of the person at this point. `outline` = [(x, y), ...] (0 to 1) when the automatic one picks the wrong person."""
    if outline:
        m = Image.new("L", im.size, 0)
        ImageDraw.Draw(m).polygon([(x * im.width, y * im.height) for x, y in outline], fill=255)
        return m.filter(ImageFilter.GaussianBlur(p.u(9)))
    f = p.cache / f"mask_{hashlib.md5(im.tobytes()).hexdigest()[:12]}_{at[0]:.2f}_{at[1]:.2f}.png"
    if f.exists():
        return Image.open(f)
    try:
        from rembg import new_session, remove
    except ImportError:
        say("  rembg is not installed: text and names go in front of people instead of behind them")
        return None
    from scipy import ndimage as nd
    global _session
    _session = _session or new_session("isnet-general-use")
    m = np.array(remove(im, session=_session, only_mask=True))
    lab, n = nd.label(nd.binary_opening(m > 120, iterations=max(1, p.u(5))))
    if not n:
        say("  no person found for a cut-out")
        return None
    y, x = min(im.height - 1, int(at[1] * im.height)), min(im.width - 1, int(at[0] * im.width))
    v = lab[y, x] or lab[tuple(nd.distance_transform_edt(lab == 0, return_distances=False, return_indices=True)[:, y, x])]
    m = np.where(nd.binary_dilation(lab == v, iterations=max(2, p.u(7))), m, 0).astype(np.uint8)
    out = Image.fromarray(m).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(max(1, p.u(2))))
    out.save(f)
    return out


def push(im, z):
    """Slow zoom with sub-pixel steps, so it never crawls or jitters."""
    w, h = im.size
    return im.transform((w, h), Image.AFFINE, (1 / z, 0, w / 2 * (1 - 1 / z), 0, 1 / z, h / 2 * (1 - 1 / z)), Image.BICUBIC)


def spaced(d, xy, text, font, track, fill, anchor="ls"):
    x, w = xy[0], width(font, text, track)
    x -= {"l": 0, "m": w / 2, "r": w}[anchor[0]]
    for c in text:
        d.text((x, xy[1]), c, font=font, fill=fill, anchor="l" + anchor[1])
        x += font.getlength(c) + track


width = lambda font, text, track=0: sum(font.getlength(c) for c in text) + track * max(0, len(text) - 1)


def fit(p, role, text, target, biggest):
    """Largest font that keeps the text inside a width."""
    s = biggest
    while s > 12 and p.font(role, s).getlength(text) > target:
        s = int(s * .97) if s > 40 else s - 1
    return p.font(role, s)


@single
def title(p, base, text, frames, sub=None, y=.38, size=.84, at=(.5, .5), outline=None, depth=True, color=WHITE):
    """Big word behind the person in the shot. Returns the clip and the lettering mask for the 'letters' transition."""
    k = key("title", hashlib.md5(base.tobytes()).hexdigest(), text, frames, sub, y, size, at, outline, depth, color, p.cfg["fonts"], p.cfg["accent"], 2)
    out, mask = p.cache / f"title_{k}.mp4", p.cache / f"title_{k}.png"
    if out.exists() and mask.exists():
        return out, mask
    f = fit(p, "display", text, p.W * size, int(p.H * .52))
    T = Image.new("L", base.size, 0)
    ImageDraw.Draw(T).text((p.W / 2, p.H * y), text, font=f, fill=255, anchor="mm")
    m = person(p, base, at, outline) if depth else None
    if m is not None:                          # keep the word readable: a mostly hidden word goes in front instead
        hidden = 1 - np.asarray(ImageChops.multiply(T, ImageOps.invert(m))).sum() / max(1, np.asarray(T).sum())
        if hidden > .45:
            say(f"  title '{text}': {hidden:.0%} of the word would be hidden, so it goes in front. Try another y, size or frame.")
            m = None
    shade = T.filter(ImageFilter.GaussianBlur(p.u(22))).point(lambda v: int(v * .42))

    def pictures():
        for i in range(frames):
            t = i / p.fps
            z, a = 1.02 + .022 * t, ease(t / .45)
            b = push(base, z)
            b.paste((0, 0, 0), (0, 0), shade.point(lambda v: int(v * a)))
            b.paste(color, (0, 0), T.point(lambda v: int(v * a)))
            if m is not None:
                b.paste(push(base, z), (0, 0), push(m, z))
            if sub:
                tagline(p, b, sub, ease((t - .5) / .4))
            yield b

    write_frames(out, pictures(), p.W, p.H, p.fr)
    L = T if m is None else ImageChops.multiply(T, ImageOps.invert(push(m, 1.02 + .022 * frames / p.fps)))
    L.save(mask)
    return out, mask


def tagline(p, im, text, a, y=.90):
    """Small line in a dark plate with an accent edge."""
    if a <= 0:
        return
    f, tr = p.font("text", p.u(76)), p.u(15)
    w, h = width(f, text, tr), p.u(118)
    x, cy = p.W / 2 - w / 2, p.H * y
    L = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    d.rectangle((x - p.u(44), cy - h / 2, x + w + p.u(40), cy + h / 2), fill=INK + (int(235 * a),))
    d.rectangle((x - p.u(44), cy - h / 2, x - p.u(34), cy + h / 2), fill=p.accent + (int(255 * a),))
    spaced(d, (x, cy), text, f, tr, WHITE + (int(255 * a),), "lm")
    im.paste(L, (0, 0), L)


def _lifted(im, m):
    """A person standing in shadow gets a little more light while the name is up."""
    a, w = np.asarray(im.convert("L"), np.float32), np.asarray(m, np.float32) / 255
    if w.sum() < 100:
        return im
    mean = float((a * w).sum() / w.sum())
    g = min(1.45, max(1.0, np.log(max(mean, 8) / 255) / np.log(105 / 255)))
    return im.point(lambda v: int(255 * (v / 255) ** (1 / g)))


@single
def freeze(p, base, name, line, frames, at=(.5, .5), side="auto", outline=None, before=None, first=True, last=True, low=False):
    """The shot that is playing stops on one frame, the place dims, the name appears, then it lets go again.
    before = the point of the person who was lit up just now, to slide the light from one friend to the next."""
    out = p.cache / f"freeze_{key(hashlib.md5(base.tobytes()).hexdigest(), name, line, frames, at, side, outline, before, first, last, low, p.cfg['fonts'], p.cfg['accent'], 3)}.mp4"
    if out.exists():
        return out
    m = person(p, base, at, outline)
    m0 = person(p, base, before) if before else None
    if m is None:
        m = Image.new("L", base.size, 0)
    dark = base.filter(ImageFilter.GaussianBlur(p.u(7))).point(lambda v: int(v * .42))
    f1, f2 = fit(p, "display", name, p.W * .40, p.u(270)), fit(p, "text", line, p.W * .44, p.u(108))
    w = max(f1.getlength(name), f2.getlength(line))
    Y = p.H - p.u(500 if low else 650)            # low: no caption underneath, so stay clear of the face
    left, right = p.u(130), p.W - p.u(190) - w
    if side == "auto":                            # the side where the name covers less of the person
        a = np.asarray(m)
        covered = lambda x: a[max(0, Y - p.u(26)):Y + p.u(356), int(max(0, x - p.u(34))):int(x + w + p.u(76))].mean()
        side = "left" if covered(left) <= covered(right) else "right"
    X = left if side == "left" else right
    lit, g = _lifted(base, m), _lifted(base, m0) if m0 else None
    sec = frames / p.fps

    def pictures():
        for i in range(frames):
            t = i / p.fps
            k = (ease((t + .03) / .32) if first else 1) * (1 - ease((t - sec + .30) / .27) if last else 1)
            q = ease(t / .32) if m0 else 1
            star = Image.blend(base, Image.blend(g, lit, q) if m0 else lit, k)
            b = Image.composite(star, Image.blend(base, dark, k), Image.blend(m0, m, q) if m0 else m)
            b = push(b, 1 + .012 * t)
            q = ease((t - .06) / .30)
            a = min(q, 1 - ease((t - sec + .26) / .22) if last else 1)
            if a > 0:
                L = Image.new("RGBA", b.size, (0, 0, 0, 0))
                d = ImageDraw.Draw(L)
                box = (X - p.u(34), Y - p.u(26), X + w + p.u(76), Y + p.u(356))
                d.rectangle(box, fill=INK + (int(140 * a),))
                d.rectangle((box[0], box[1], box[0] + p.u(14), box[1] + (box[3] - box[1]) * q), fill=p.accent + (int(255 * a),))
                d.text((X + p.u(14), Y + p.u(216)), name, font=f1, fill=WHITE + (int(255 * a),), anchor="ls")
                d.text((X + p.u(18), Y + p.u(326)), line, font=f2, fill=(222, 232, 246, int(255 * a)), anchor="ls")
                b.paste(L, (0, 0), L)
            yield b

    return write_frames(out, pictures(), p.W, p.H, p.fr)


def cover(p, path, cy=.42):
    return ImageOps.fit(open_photo(path), (p.W, p.H), Image.LANCZOS, centering=(.5, cy))


@single
def stopmotion(p, photos, frames, each, name="cold", cy=.42):
    """Photos taken one after another, flipped fast enough to read as movement (about 0.2 s each)."""
    from .look import apply_grade
    files = [p.photo(q) for q in photos]
    out = p.cache / f"flip_{key([str(f) for f in files], frames, each, name, cy, p.W, 1)}.mp4"
    if out.exists():
        return out
    P = [cover(p, f, cy) for f in files]
    pics = (push(P[min(len(P) - 1, int(i / p.fps / each + 1e-6))], 1 + .012 * i / p.fps) for i in range(frames))
    return apply_grade(p, write_frames(out.with_suffix(".raw.mp4"), pics, p.W, p.H, p.fr), name, out)


@single
def prints(p, photos, frames, name="cold"):
    """Photos laid on a table one by one, over a soft version of the first."""
    from .look import apply_grade
    files = [p.photo(q) for q in photos]
    out = p.cache / f"prints_{key([str(f) for f in files], frames, name, p.W, 1)}.mp4"
    if out.exists():
        return out
    bg = cover(p, files[0]).filter(ImageFilter.GaussianBlur(p.u(40))).point(lambda v: int(v * .5))
    rng, C = np.random.default_rng(len(files)), []
    for j, f in enumerate(files):
        im = open_photo(f)
        im.thumbnail((int(p.W * .62), int(p.H * (.80 if im.height > im.width else .72))), Image.LANCZOS)
        c = Image.new("RGBA", (im.width + p.u(44), im.height + p.u(44)), (246, 246, 242, 255))
        c.paste(im, (p.u(22), p.u(22)))
        c = c.rotate(float(rng.uniform(-6, 6)), Image.BICUBIC, expand=True)
        C.append((c, p.W / 2 + (-1) ** j * p.W * .06 * (len(files) > 1), p.H / 2 + float(rng.uniform(-.03, .03)) * p.H))
    step = frames / p.fps / len(C)

    def pictures():
        for i in range(frames):
            t, b = i / p.fps, bg.convert("RGBA")
            for j, (c, x, y) in enumerate(C):
                a = ease((t - j * step) / .35)
                if a <= 0:
                    break
                q = c if a == 1 else c.copy()
                if a < 1:
                    q.putalpha(c.getchannel("A").point(lambda v: int(v * a)))
                pos = int(x - c.width / 2), int(y - c.height / 2 + (1 - a) * p.u(60))
                s = Image.new("RGBA", b.size, (0, 0, 0, 0))
                s.paste((0, 0, 0, 120), (pos[0] + p.u(12), pos[1] + p.u(20)), q.getchannel("A").point(lambda v: v // 2))
                b.alpha_composite(s.filter(ImageFilter.GaussianBlur(p.u(14))))
                s = Image.new("RGBA", b.size, (0, 0, 0, 0))
                s.paste(q, pos)
                b.alpha_composite(s)
            yield push(b.convert("RGB"), 1 + .01 * t)

    return apply_grade(p, write_frames(out.with_suffix(".raw.mp4"), pictures(), p.W, p.H, p.fr), name, out)


# ---------------------------------------------------------------- overlays: small moving pictures with a see-through background
@single
def _overlay(p, name, w, h, frames, draw, *parts):
    out = p.cache / f"{name}_{key(name, w, h, frames, parts, p.cfg['fonts'], p.cfg['accent'], 2)}.mov"
    if out.exists():
        return out
    w, h = w + w % 2, h + h % 2
    sec = frames / p.fps

    def pictures():
        for i in range(frames):
            t = i / p.fps
            a = min(ease(t / .3), ease((sec - t) / .3))
            im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            draw(im, t, a)
            if a < 1:
                im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
            yield im

    return write_frames(out, pictures(), w, h, p.fr, alpha=True)


def tag(p, big, small, frames, note=None):
    """Where are we: day and place, top left. Shows for a few seconds, then gets out of the way."""
    f1, f2 = p.font("display", p.u(70)), p.font("text", p.u(56))
    w = int(f1.getlength(big) + p.u(22) + f2.getlength(small) + p.u(80))
    if note:
        w = max(w, int(f2.getlength(note) + p.u(80)))
    h = p.u(166 if note else 104)

    def draw(im, t, a):
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w, h), fill=INK + (165,))
        d.rectangle((0, 0, p.u(10), h * ease(t / .4)), fill=p.accent + (255,))
        d.text((p.u(38), p.u(76)), big, font=f1, fill=WHITE + (255,), anchor="ls")
        d.text((p.u(38) + f1.getlength(big) + p.u(22), p.u(76)), small, font=f2, fill=WHITE + (255,), anchor="ls")
        if note:
            d.text((p.u(38), p.u(142)), note, font=f2, fill=(190, 204, 222, 255), anchor="ls")

    return _overlay(p, "tag", w, h, frames, draw, big, small, note)


def counter(p, before, after, total, frames, failed=False):
    """Progress toward the goal: circles that tick off. Gives a trip vlog a reason to keep watching."""
    r, gap = p.u(34), p.u(26)
    w, h = total * (2 * r + gap) + p.u(190), p.u(124)
    f = p.font("display", p.u(66))

    def draw(im, t, a):
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), p.u(24), fill=INK + (190,))
        for i in range(total):
            cx, cy = p.u(36) + r + i * (2 * r + gap), h / 2
            k = 1 if i < before else ease((t - .55) / .35) if i < after else 0
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(200, 212, 228, 255), width=p.u(5))
            if k > 0:
                q = r * k
                d.ellipse((cx - q, cy - q, cx + q, cy + q), fill=(90, 190, 255, 255))
                if k > .7:
                    d.line([(cx - r * .42, cy), (cx - r * .1, cy + r * .34), (cx + r * .46, cy - r * .34)], fill=WHITE + (255,), width=p.u(8), joint="curve")
            elif failed and i == after and t > .7:
                q = r * .45
                for s in (1, -1):
                    d.line([(cx - q, cy - s * q), (cx + q, cy + s * q)], fill=(255, 80, 64, 255), width=p.u(9))
        n = after if t > .7 else before
        d.text((w - p.u(36), h / 2), f"{n}/{total}", font=f, fill=WHITE + (255,), anchor="rm")

    return _overlay(p, "count", w, h, frames, draw, before, after, total, failed), w, h


def word(p, text, frames, size=.5, color=WHITE):
    """One calm line over the picture. Use it for a real beat in the story, not to fill a gap."""
    f = fit(p, "display", text, p.W * size, int(p.H * .3))
    x0, y0, x1, y1 = f.getbbox(text)
    m = p.u(40)
    w, h = x1 - x0 + 2 * m, y1 - y0 + 2 * m
    T = Image.new("L", (w + w % 2, h + h % 2), 0)
    ImageDraw.Draw(T).text((m - x0, m - y0), text, font=f, fill=255)
    S = T.filter(ImageFilter.GaussianBlur(p.u(14))).point(lambda v: min(255, int(v * .9)))

    def draw(im, t, a):
        im.paste((0, 0, 0, 255), (0, 0), S)
        im.paste(color + (255,), (0, 0), T)

    return _overlay(p, "word", w, h, frames, draw, text, size, color), w, h


def picture(p, file, frames, height=.42):
    """A real object or photo that explains the joke, instead of a word. Floats in, drifts, leaves."""
    im = Image.open(p.photo(file)).convert("RGBA")
    if im.height < 2 or im.width < 2:
        raise VlogError(f"{file}: picture is too small")
    h = int(p.H * height)
    im = im.resize((max(2, int(im.width * h / im.height)), h), Image.LANCZOS)
    m = p.u(50)
    w, hh = im.width + 2 * m, im.height + 2 * m
    S = Image.new("L", (w + w % 2, hh + hh % 2), 0)
    S.paste(im.getchannel("A").point(lambda v: v * 2 // 5), (m + p.u(8), m + p.u(18)))
    S = S.filter(ImageFilter.GaussianBlur(p.u(14)))

    def draw(c, t, a):
        dy = int(p.u(7) * math.sin(t * 1.6) + (1 - a) * p.u(36))
        c.paste((0, 0, 0, 255), (0, dy), S)
        L = Image.new("RGBA", c.size, (0, 0, 0, 0))
        L.paste(im, (m, m + dy))
        c.alpha_composite(L)

    return _overlay(p, "pic", w, hh, frames, draw, str(file), height), w, hh
