"""Turns an Edit into a film. Every shot is cached on its own; then one single pass joins everything,
so frames are never dropped or doubled between shots."""
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from . import look, transitions
from .core import COLOR, VlogError, encoder, key, lock, parallel, read_frames, require, run, say, single

VERSION = 3


def clip_filter(p, r, s):
    """The ffmpeg filters that give a clip its framing and colour."""
    z, (cx, cy) = s.get("zoom", 1.0), s.get("at", (.5, .5))
    tall = r["h"] > r["w"]
    f = [look.tonemap()] if r.get("hdr") else []
    if tall and s.get("fit", "blur") == "blur":           # upright phone video: the whole picture over a soft copy of itself
        pre = ",".join(f + ["split[a][b]"])
        g = (f"{pre};[a]scale=320:180:force_original_aspect_ratio=increase,crop=320:180,gblur=9,eq=brightness=-.12,scale={p.W}:{p.H}[c];"
             f"[b]scale=-2:{p.H}[d];[c][d]overlay=(W-w)/2:0")
        f = [g]
    else:
        w = round(p.W * z / 2) * 2
        h = round(p.H * z / 2) * 2
        f += [f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={p.W}:{p.H}:(iw-ow)*{cx}:(ih-oh)*{cy}"]
    if s.get("lift"):
        f += [f"eq=gamma={s['lift']}:contrast=1.05", "hqdn3d=3:2:5:4"]
    g = look.grade(s.get("grade", "none"))
    return f + ([g] if g else [])


def part(p, s, pre, post):
    """(file, frames to skip) for one shot, with extra frames before and after when a transition needs them."""
    if s.get("make"):
        got = s["make"]()
        if len(got) == 3:                                   # a title also returns its lettering
            s["letters"] = got[1]
            return got[0], got[2]
        return got
    if s.get("black"):
        return None, 0
    r, n = p.clip(s["clip"]), s["n"]
    back = min(pre, int(s["t"] / s["speed"] * p.fps))       # real pictures from before the in point, if there are any
    start, total = s["t"] - back / p.fps * s["speed"], back + n + post
    if s.get("view"):
        from .view360 import shot
        return _padded(p, shot(p, r, start, total, s["view"], s["speed"], s.get("grade", "none")), pre - back), 0
    if s.get("steady"):
        o = s["steady"] if isinstance(s["steady"], dict) else {}
        return _padded(p, look.steady(p, r["file"], start, total, s["speed"], at=s.get("at", (.5, .5)), name=s.get("grade", "none"), **o), pre - back), 0
    out = p.cache / f"clip_{key(r['file'], s['t'], n, s['speed'], pre, post, [s.get(k) for k in ('grade', 'zoom', 'at', 'lift', 'fit')], p.W, p.H, p.fr, VERSION)}.mp4"
    with lock(out):
        if not out.exists():
            _make_clip(p, r, s, out, start, total, pre - back, pre + n + post)
    return out, 0


def _make_clip(p, r, s, out, start, total, missing, frames):
    sp, need = s["speed"], (total + 3) / p.fps * s["speed"]
    chain = [f"setpts=(PTS-STARTPTS)/{sp}"]
    if sp > 1.6 and r["fps"] / sp < p.fps * 4:
        chain.append(f"tmix=frames={min(8, max(2, round(sp)))}")     # fast motion keeps a natural blur
    chain += [f"fps={p.fr}"] + clip_filter(p, r, s)
    chain += [f"tpad=start={missing}:start_mode=clone:stop=-1:stop_mode=clone", "setsar=1,format=yuv420p"]
    tmp = out.with_suffix(".tmp.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0, start):.4f}", "-t", f"{need + .2:.4f}", "-i", r["file"], "-map_metadata", "-1", "-filter_complex", f"[0:v:0]{','.join(chain)}[v]",
         "-map", "[v]", "-frames:v", frames] + encoder("part") + COLOR + ["-an", tmp])
    tmp.replace(out)


@single
def _padded(p, f, missing):
    if missing <= 0:
        return f
    out = f.with_name(f"{f.stem}_p{missing}.mp4")
    if not out.exists():
        tmp = out.with_suffix(".tmp.mp4")
        run(["ffmpeg", "-v", "error", "-y", "-i", f, "-vf", f"tpad=start={missing}:start_mode=clone"] + encoder("part") + COLOR + [tmp])
        tmp.replace(out)
    return out


def frame_of(p, s):
    f, skip = part(p, {**s, "n": 2}, 0, 0)
    return Image.fromarray(next(iter(read_frames(f, p.W, p.H, 1))).copy())


def joints(p, segs):
    """Half length in frames of the transition into every shot. A title opens into the next shot through its letters."""
    H = [0] * len(segs)
    for i in range(1, len(segs)):
        a, b = segs[i - 1], segs[i]
        if a.get("title") and not b["tr"] and not b.get("title") and not b.get("black"):
            b["tr"] = "letters"
        if b["tr"] == "letters" and not a.get("title"):
            raise VlogError(f"Shot {i + 1}: 'letters' only works right after a title")
        if b["tr"]:
            want = b["h"] or p.frames({"letters": .5, "dissolve": .27, "melt": .3}.get(b["tr"], .3))
            H[i] = max(0, min(want, (b["n"] - 2) // 2, (a["n"] - H[i - 1] - 2)))
    return H


def film(p, segs, H, files):
    """Yield every frame of the film, in order."""
    black = np.zeros((p.H, p.W, 3), np.uint8)
    tail = None                                              # what the last shot hands over to the transition
    for i, s in enumerate(segs):
        hin, hout = H[i], H[i + 1] if i + 1 < len(segs) else 0
        f, skip = files[i]
        made = bool(s.get("make"))
        src = iter([]) if f is None else read_frames(f, p.W, p.H, None, 0, f"select='gte(n,{skip})',setpts=N/({p.fr})/TB" if skip else "")
        last = [black]

        def nxt():
            x = next(src, None)
            if x is not None:
                last[0] = x
            return last[0]

        if hin:
            before = [] if made or f is None else [nxt() for _ in range(hin)]
            head = [nxt() for _ in range(hin)]
            B = (before or [head[0]] * hin) + head
            letters = None
            if s["tr"] == "letters":
                letters = np.asarray(Image.open(segs[i - 1]["letters"]).convert("L"))
            yield from transitions.compose(s["tr"], tail, B, letters)
        for _ in range(s["n"] - hin - hout):
            yield nxt()
        if hout:
            tail = [nxt() for _ in range(hout)]
            tail += [tail[-1]] * hout if made or f is None else [nxt() for _ in range(hout)]
        src.close() if hasattr(src, "close") else None


def ass(p, caps, H, segs, path):
    """One subtitle file for the whole film. Captions wait until a transition is over."""
    f = p.font("caption", 100)
    name, style = f.getname()
    bold = -1 if "bold" in (style or "").lower() or "bold" in name.lower() else 0
    try:                                                     # variable fonts: ask for the weight by family and bold flag
        f.get_variation_names()
        bold = -1
    except (OSError, AttributeError):
        pass
    size = round(p.cfg["caption_size"] * p.H)
    busy, t = [], 0
    for h, s in zip(H, segs):
        if h:
            busy.append(((t - h) / p.fps, (t + h) / p.fps))
        t += s["n"]
    c = lambda x: f"{int(x // 3600)}:{int(x // 60) % 60:02d}:{x % 60:05.2f}"
    L = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {p.W}", f"PlayResY: {p.H}", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
         "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
         f"Style: cap,{name},{size},&H00FFFFFF,&H00FFFFFF,&H00140C08,&H78000000,{bold},0,0,0,100,100,0,0,1,{max(2, p.u(6))},{max(1, p.u(3))},2,{round(p.W * .08)},{round(p.W * .08)},{round(p.H * .068)},1",
         "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]
    for a, b, text in sorted(caps):
        for x, y in busy:
            if x < a < y:
                a = y
            if x < b < y and a < x:
                b = x
        if b - a > .15:
            text = text.replace("{", "(").replace("}", ")").replace("\n", r"\N")
            L.append(f"Dialogue: 0,{c(a)},{c(b)},cap,,0,0,0,,{{\\fad(60,60)}}{text}")
    path.write_text("\n".join(L) + "\n", encoding="utf8")


def render(e, out=None):
    """Make the film. Returns the path of the finished file."""
    require("ffmpeg", "ffprobe")
    p, segs = e.p, e.segs
    if not segs:
        raise VlogError("The edit is empty")
    for w in e.warnings:
        say("  note:", w)
    H = joints(p, segs)
    total = sum(s["n"] for s in segs)
    say(f"{'Draft' if p.draft else 'Film'}: {len(segs)} shots, {total / p.fps:.1f}s, {sum(h > 0 for h in H)} transitions, {len(e.overlays)} graphics")
    after = H[1:] + [0]
    made = [i for i, s in enumerate(segs) if s.get("make")]
    clips = [i for i in range(len(segs)) if i not in set(made)]
    files = [None] * len(segs)

    def one(i):
        try:
            files[i] = part(p, segs[i], H[i], after[i])
        except (RuntimeError, OSError) as x:
            raise VlogError(f"Shot {i + 1} ({segs[i].get('label') or segs[i].get('clip')}): {x}")

    parallel(one, clips, 6)
    parallel(one, made, 2)
    over = []
    for o in e.overlays:
        f, w, h = o["make"]()
        x = o["x"] * p.W - (w if o["x"] > .8 else w / 2 if .2 < o["x"] <= .8 else 0)
        over.append((f, o["t"], round(x), round(o["y"] * p.H)))
    say("  pictures ready")
    from .mix import soundtrack
    sound = soundtrack(e)
    say("  sound ready")
    ass(p, e.caps, H, segs, p.cache / "captions.ass")
    out = Path(out) if out else p.root / "out" / f"{p.cfg['name']}{' draft' if p.draft else ''}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.mp4")
    ins, g, v = [], "", "0:v"
    for k, (f, t, x, y) in enumerate(over, 1):
        ins += ["-itsoffset", f"{t:.4f}", "-i", str(f)]
        g += f"[{v}][{k}:v]overlay={x}:{y}:eof_action=pass:format=auto[o{k}];"
        v = f"o{k}"
    # captions.ass is named without a folder because drive letters break ffmpeg's filter syntax on Windows
    g += f"[{v}]ass=captions.ass,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{p.W}x{p.H}", "-r", p.fr, "-i", "-"] + ins + ["-i", str(sound), "-filter_complex", g, "-map", "[v]", "-map", f"{len(over) + 1}:a",
           "-r", p.fr, "-frames:v", str(total)] + encoder("final") + COLOR + ["-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", str(tmp)]
    log = open(p.cache / "render.log", "wb+")
    w = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=log, cwd=p.cache)
    done = 0
    try:
        for f in film(p, segs, H, files):
            w.stdin.write(f.tobytes())
            done += 1
            if done % 1500 == 0:
                say(f"  {done}/{total} frames")
        w.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    code = w.wait()
    log.seek(0)
    err = log.read().decode("utf8", "replace").strip()
    log.close()
    if code or done != total:
        raise VlogError(f"The final pass failed after {done} of {total} frames: {err[-900:]}")
    tmp.replace(out)
    say(out)
    return out
