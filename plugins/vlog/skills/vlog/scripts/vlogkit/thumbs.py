"""Thumbnails that look like the video, and a mock page to judge them at the size people really see."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import graphics as G
from .core import VlogError, read_frames, say
from .media import grab


def sharpest(p, clip, t, span=.6):
    """The time of the least blurred frame around t."""
    import cv2
    r = p.clip(clip)
    a = max(0, t - span)
    f = list(read_frames(r["file"], 960, 540, max(2, round(span * 2 * p.fps)), a, f"fps={p.fr}"))
    if not f:
        raise VlogError(f"{clip}: no picture at {t}")
    return round(a + int(np.argmax([cv2.Laplacian(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY), cv2.CV_64F).var() for x in f])) / p.fps, 3)


def _base(e, source, t, look):
    return e._base(source, sharpest(e.p, source, t) if t is not None and not e.p.clip(source).get("view360") else t, look)


def bars(p, im, h=.096):
    im = im.copy()
    d, b = ImageDraw.Draw(im), round(p.H * h)
    d.rectangle((0, 0, p.W, b), fill=(0, 0, 0))
    d.rectangle((0, p.H - b, p.W, p.H), fill=(0, 0, 0))
    return im


def title_card(e, source, t, text, out, y=.37, size=.92, at=(.5, .5), outline=None, letterbox=False, **look):
    """The video's own title screen as a thumbnail: a big word behind the person."""
    p, im = e.p, _base(e, source, t, look)
    f = G.fit(p, "display", text, p.W * size, int(p.H * .55))
    L = Image.new("L", im.size, 0)
    ImageDraw.Draw(L).text((p.W / 2, p.H * y), text, font=f, fill=255, anchor="mm")
    S = L.filter(ImageFilter.GaussianBlur(p.u(26))).point(lambda v: int(v * .45))
    m = G.person(p, im, at, outline)
    top = im.copy()
    im.paste((0, 0, 0), (0, 0), S)
    im.paste(G.WHITE, (0, 0), L)
    if m is not None:
        im.paste(top, (0, 0), m)
    return save(p, bars(p, im) if letterbox else im, out)


def still(e, source, t, text, out, letterbox=True, **look):
    """A paused frame with the film's own subtitle. Works when one real line is funny on its own."""
    p, im = e.p, _base(e, source, t, look)
    im = bars(p, im) if letterbox else im
    f = G.fit(p, "caption", text, p.W * .86, p.u(220))
    y = p.H * (.80 if letterbox else .86)
    S = Image.new("L", im.size, 0)
    ImageDraw.Draw(S).text((p.W / 2, y), text, font=f, fill=255, anchor="mm", stroke_width=p.u(14))
    im.paste((0, 0, 0), (0, 0), S.filter(ImageFilter.GaussianBlur(p.u(9))).point(lambda v: int(v * .85)))
    ImageDraw.Draw(im).text((p.W / 2, y), text, font=f, fill=(255, 255, 255), anchor="mm", stroke_width=p.u(5), stroke_fill=G.INK)
    return save(p, im, out)


def words(e, source, t, text, out, xy=(.94, .2), anchor="r", height=.15, **look):
    """One strong picture of people with a few small lowercase words."""
    p, im = e.p, _base(e, source, t, look)
    f = G.fit(p, "text", text, p.W * .6, int(p.H * height))
    L = Image.new("L", im.size, 0)
    ImageDraw.Draw(L).text((p.W * xy[0], p.H * xy[1]), text, font=f, fill=255, anchor=anchor + "s")
    im.paste((0, 0, 0), (0, 0), L.filter(ImageFilter.GaussianBlur(p.u(20))).point(lambda v: int(v * .5)))
    im.paste(G.WHITE, (0, 0), L)
    return save(p, im, out)


def save(p, im, out):
    im = im.resize((1280, 720), Image.LANCZOS)
    for q in (95, 90, 84):                    # YouTube takes at most 2 MB
        im.save(out, quality=q)
        if Path(out).stat().st_size < 2e6:
            break
    say(out)
    return out


def mock(p, mine, others, out, channel="your channel"):
    """mine and others = [(picture file, title), ...]. A dark video page with your options between real ones,
    plus a row at phone size. If yours cannot be read there, it does not work."""
    cells, o = [], list(others)
    for m in mine:
        cells.append((*m, True))
        if o:
            cells.append((*o.pop(0), False))
    cells += [(*x, False) for x in o]
    w, h, cols = 620, 349, 3
    rows = -(-len(cells) // cols)
    S = Image.new("RGB", (cols * 650 + 30, rows * 480 + 150), (15, 15, 15))
    d, f1, f2 = ImageDraw.Draw(S), p.font("text", 27), p.font("text", 21)
    for i, (file, title, own) in enumerate(cells):
        x, y = 30 + i % cols * 650, 20 + i // cols * 480
        k = Image.new("L", (w, h), 0)
        ImageDraw.Draw(k).rounded_rectangle((0, 0, w - 1, h - 1), 18, fill=255)
        S.paste(ImageOps.fit(Image.open(file).convert("RGB"), (w, h), Image.LANCZOS), (x, y), k)
        d.ellipse((x, y + h + 14, x + 46, y + h + 60), fill=(170, 60, 70) if own else (70, 76, 90))
        line, L = "", []
        for word in title.split():
            if f1.getlength(f"{line} {word}") > w - 70 and line:
                L, line = L + [line], word
            else:
                line = f"{line} {word}".strip()
        for r, s in enumerate((L + [line])[:2]):
            d.text((x + 60, y + h + 12 + r * 32), s, font=f1, fill=(241, 241, 241))
        d.text((x + 60, y + h + 16 + 32 * min(2, len(L) + 1)), channel if own else "", font=f2, fill=(170, 170, 170))
    for i, (file, *_) in enumerate(mine):
        S.paste(ImageOps.fit(Image.open(file).convert("RGB"), (168, 94), Image.LANCZOS), (30 + i * 190, rows * 480 + 36))
    S.save(out, quality=90)
    say(out)
    return out


__all__ = ["sharpest", "title_card", "still", "words", "mock", "grab"]
