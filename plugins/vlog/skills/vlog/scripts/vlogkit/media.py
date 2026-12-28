"""Look at footage before cutting it: index, contact sheets, single frames."""
import json
import re

from PIL import Image, ImageDraw, ImageOps

from .core import PHOTO, VIDEO, VlogError, clock, parallel, probe, run, say


def register_heic():
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass


def open_photo(path):
    register_heic()
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def inventory(p):
    """Index every video in the footage folders into .vlog/clips.json."""
    files = []
    for d in p.cfg["footage"]:
        base = p.root / d
        if not base.exists():
            raise VlogError(f"Footage folder not found: {base}")
        files += [f for f in base.rglob("*") if f.suffix.lower() in VIDEO and not f.name.startswith("._")]
    if not files:
        raise VlogError("No videos found in the footage folders")

    def one(f):
        try:
            return probe(f)
        except Exception as e:
            say(f"  skipped {f.name}: {str(e)[:120]}")

    rows = [r for r in parallel(one, sorted(files), 12) if r and r.get("w")]
    out = {}
    for r in sorted(rows, key=lambda r: (r["made"] or "", r["file"])):
        k = r["id"]
        while k in out:                         # two cameras can use the same file name
            m = re.search(r"~(\d+)$", k)
            k = f"{k[:m.start()]}~{int(m[1]) + 1}" if m else k + "~2"
        r["id"] = k
        out[k] = r
    (p.work / "clips.json").write_text(json.dumps(out, indent=1), encoding="utf8")
    p._clips = out
    kinds = {}
    for r in out.values():
        s = f"{r['w']}x{r['h']} {r['fps']:g}fps" + (" HDR" if r["hdr"] else "") + (" 360" if r["view360"] else "")
        kinds.setdefault(s, []).append(r["seconds"])
    say(f"{len(out)} clips, {sum(r['seconds'] for r in out.values()) / 60:.0f} minutes")
    for s, v in sorted(kinds.items(), key=lambda q: -sum(q[1])):
        say(f"  {s}: {len(v)} clips, {sum(v) / 60:.1f} min")
    return out


def grab(p, clip, t, w=480, view=None):
    """One frame as a picture. `clip` is a clip name or a file."""
    r = p.clip(clip) if not isinstance(clip, dict) else clip
    h = round(w * 9 / 16 / 2) * 2
    if r.get("view360"):
        from .view360 import still
        return still(p, r, t, view or (0, 0, 100), w, h)
    vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:-1:-1,format=yuvj420p"
    b = run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", r["file"], "-map", "0:v:0", "-frames:v", "1", "-vf", vf, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"])
    import io
    return Image.open(io.BytesIO(b)).convert("RGB")


def grid(cells, out, cols=4, w=480):
    """cells = [(label, picture)] in one labelled sheet."""
    if not cells:
        raise VlogError("Nothing to put on the sheet")
    h = max(c[1].height for c in cells)
    S = Image.new("RGB", (cols * (w + 4), -(-len(cells) // cols) * (h + 20)), (14, 14, 14))
    d = ImageDraw.Draw(S)
    for i, (label, im) in enumerate(cells):
        x, y = i % cols * (w + 4), i // cols * (h + 20)
        S.paste(im, (x, y + 18))
        d.text((x + 3, y + 2), label, fill=(255, 225, 90))
    S.save(out, quality=88)
    return out


def sheets(p, only=None, per=48):
    """Contact sheets of all clips, a few frames each, longer clips get more."""
    jobs = []
    for r in p.clips.values():
        if only and not any(o.lower() in r["id"].lower() for o in only):
            continue
        n = max(2, min(14, round(2 + r["seconds"] / 25)))
        jobs += [(r, r["seconds"] * (i + .5) / n) for i in range(n)]

    def one(j):
        try:
            return f"{j[0]['id']} @{j[1]:.0f}", grab(p, j[0], j[1], 320)
        except Exception:
            return None

    cells = [c for c in parallel(one, jobs, 10) if c]
    d = p.work / "sheets"
    d.mkdir(exist_ok=True)
    for f in d.glob("clips_*.jpg"):
        f.unlink()
    outs = [grid(cells[i:i + per], d / f"clips_{i // per:02d}.jpg", 6, 320) for i in range(0, len(cells), per)]
    for o in outs:
        say(o)
    return outs


def photo_sheets(p, per=60):
    """The same for photos. The best title pictures and thumbnails are often here."""
    fs = [f for d in p.cfg["footage"] for f in sorted((p.root / d).rglob("*")) if f.suffix.lower() in PHOTO]

    def one(f):
        try:
            im = open_photo(f)
            im.thumbnail((250, 190))
            return f.stem[:34], im
        except Exception:
            return None

    cells = [c for c in parallel(one, fs, 8) if c]
    d = p.work / "sheets"
    d.mkdir(exist_ok=True)
    outs = [grid(cells[i:i + per], d / f"photos_{i // per:02d}.jpg", 10, 250) for i in range(0, len(cells), per)]
    for o in outs:
        say(o)
    return outs


def stills(p, specs, out):
    """specs like 'GX0123@14.5'. Use this to choose exact moments before writing the edit."""
    cells = parallel(lambda s: (s, grab(p, s.rpartition("@")[0], float(s.rpartition("@")[2]), 640)), specs, 8)
    return grid(cells, out, 4, 640)


def film_stills(film, times, out, w=640):
    r = {"file": str(film), "view360": False}
    return grid(parallel(lambda t: (clock(t), grab(None, r, t, w)), times, 6), out, 4, w)
