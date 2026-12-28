"""Everything a strict reviewer needs to judge a film without playing it: a shot list, frame sheets and every transition."""
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from .core import clock, parallel, read_frames, say
from .render import joints

BRIEF = Path(__file__).resolve().parents[2] / "templates" / "review-brief.md"
PARTS = {
    "story": "the whole film: opening, story, pacing, ending. Would a stranger keep watching? Is every person introduced in a way that makes sense at that moment?",
    "motion": "every transition, camera move, speed change, graphic and caption. Anything that bounces, shakes, flashes by, covers a face, or reads as a template?",
    "sound": "music and sound, by measurement: song changes, holes, songs that sink or drop out, talk that is buried, effects without a reason.",
}


def packet(e, film, out=None):
    p = e.p
    d = Path(out) if out else p.work / "review"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    H, t, L = joints(p, e.segs), 0, ["shot | from-to | what | transition in | what is said"]
    joins = []
    for i, s in enumerate(e.segs):
        a, b = t / p.fps, (t + s["n"]) / p.fps
        said = " / ".join(x[2] for x in e.caps if a - .05 <= x[0] < b)
        L.append(f"{i + 1} | {clock(a)}-{clock(b)} | {s.get('label') or s['clip']} | {s['tr'] or 'cut'} | {said}")
        if H[i]:
            joins.append((a, s["tr"], H[i]))
        t += s["n"]
    L += ["", "songs:"] + [f"{c['song']}: {clock(max(0, c['t0']))}-{clock(c['t1'] if c['t1'] is not None else t / p.fps)}, from {clock(max(0, c['off']))} of the song" for c in e.cues]
    L += ["", "sound effects:"] + [f"{clock(q['t'])} {q['name']}" for q in sorted(e.fx, key=lambda q: q["t"])]
    (d / "shotlist.txt").write_text("\n".join(L), encoding="utf8")
    w, h, cols, rows = 384, 216, 6, 8
    A = list(read_frames(film, w, h, None, 0, "fps=2"))
    for k in range(0, len(A), cols * rows):
        S = Image.new("RGB", (cols * w, rows * h))
        g = ImageDraw.Draw(S)
        for i, f in enumerate(A[k:k + cols * rows]):
            x, y = i % cols * w, i // cols * h
            S.paste(Image.fromarray(f), (x, y))
            g.rectangle((x, y, x + 44, y + 13), fill=(200, 30, 30))
            g.text((x + 3, y + 1), clock((k + i) / 2), fill="white")
        S.save(d / f"frames_{k // (cols * rows):02d}_{clock(k / 2).replace(':', 'm')}.jpg", quality=84)

    def strip(j):
        a, kind, n = j
        f = list(read_frames(film, 256, 144, n * 2 + 2, max(0, a - (n + 1) / p.fps)))
        return f"{clock(a)} {kind}", [f[min(len(f) - 1, round(i * (len(f) - 1) / 7))] for i in range(8)]

    T = parallel(strip, joins, 6)
    for k in range(0, len(T), 12):
        S = Image.new("RGB", (8 * 258, len(T[k:k + 12]) * 160), (14, 14, 14))
        g = ImageDraw.Draw(S)
        for r, (label, f) in enumerate(T[k:k + 12]):
            g.text((4, r * 160 + 1), label, fill=(255, 225, 90))
            for c, x in enumerate(f):
                S.paste(Image.fromarray(x), (c * 258, r * 160 + 14))
        S.save(d / f"transitions_{k // 12:02d}.jpg", quality=86)
    base = BRIEF.read_text(encoding="utf8")
    for name, job in PARTS.items():
        (d / f"brief-{name}.md").write_text(base.replace("{{FILM}}", str(Path(film).resolve().as_posix())).replace("{{PACKET}}", d.as_posix())
                                            .replace("{{JOB}}", job).replace("{{LENGTH}}", clock(t / p.fps)).replace("{{OUT}}", (d / f"notes-{name}").as_posix()), encoding="utf8")
    say(f"Review packet: {d}")
    return d
