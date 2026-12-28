#!/usr/bin/env python3
"""vlog.py: every step of making a vlog from the command line. Run `python vlog.py -h` for the list."""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

NEED = {"numpy": "numpy", "scipy": "scipy", "cv2": "opencv-python-headless", "PIL": "pillow"}
NICE = {"faster_whisper": ("faster-whisper", "captions and cutting by words"), "rembg": ("rembg[cpu]", "titles and names behind people"), "pillow_heif": ("pillow-heif", "iPhone HEIC photos")}


def doctor(_=None):
    """Report what is installed. Installs nothing: ask the user first, then run the printed commands."""
    ok, pip = True, []
    print(f"Python {sys.version.split()[0]}" + ("" if sys.version_info >= (3, 10) else "  TOO OLD, needs 3.10"))
    for t in ("ffmpeg", "ffprobe"):
        w = shutil.which(t)
        print(f"{t}: {w or 'MISSING'}")
        ok &= bool(w)
    for m, pk in NEED.items():
        f = importlib.util.find_spec(m)
        print(f"{pk}: {'ok' if f else 'MISSING'}")
        if not f:
            ok = False
            pip.append(pk)
    for m, (pk, why) in NICE.items():
        f = importlib.util.find_spec(m)
        print(f"{pk}: {'ok' if f else 'not installed'}  ({why})")
        if not f:
            pip.append(pk)
    if shutil.which("ffmpeg"):
        from vlogkit.core import find_font, has_filter, has_nvenc
        print("video encoder:", "NVIDIA graphics card" if has_nvenc() else "processor (slower, same quality)")
        for f, why in (("ass", "captions"), ("zscale", "correct colours from HDR phones"), ("v360", "360 footage")):
            print(f"ffmpeg {f}: {'ok' if has_filter(f) else 'missing'}  ({why})")
            ok &= f != "ass" or has_filter(f)
        for r in ("display", "text"):
            print(f"{r} font:", " ".join(str(x) for x in find_font(r) if x))
    else:
        print("Get ffmpeg:  winget install Gyan.FFmpeg   |   brew install ffmpeg-full   |   sudo apt install ffmpeg")
    if pip:
        print("To install the rest:\n  python -m pip install " + " ".join(f'"{x}"' if "[" in x else x for x in pip))
    print("Ready" if ok else "Not ready yet")
    return 0 if ok else 1


def init(a):
    d = Path(a.folder)
    d.mkdir(parents=True, exist_ok=True)
    for s in ("footage", "songs", "sfx"):
        (d / s).mkdir(exist_ok=True)
    f = d / "vlog.json"
    if f.exists():
        raise SystemExit(f"{f} already exists")
    f.write_text(json.dumps({"name": a.name, "footage": a.footage or ["footage"], "corrections": {}, "censor": True}, indent=2), encoding="utf8")
    if not (d / "edit.py").exists():
        shutil.copy(HERE.parent / "templates" / "edit.py", d / "edit.py")
    (d / ".gitignore").write_text(".vlog/\nout/\nfootage/\nsongs/\nsfx/\n", encoding="utf8")
    print(f"Made {d.resolve()}\nPut clips in footage/ (or point vlog.json at your folders) and songs in songs/, then run: inventory")


def load(a):
    """Run the project's edit.py and return its Edit, called `film`."""
    f = Path(a.project) / "edit.py"
    if not f.exists():
        raise SystemExit(f"No edit.py in {Path(a.project).resolve()}")
    os.environ["VLOG_DRAFT"] = "1" if getattr(a, "draft", False) else os.environ.get("VLOG_DRAFT", "0")
    spec = importlib.util.spec_from_file_location("edit_script", f)
    m = importlib.util.module_from_spec(spec)
    here = os.getcwd()
    os.chdir(f.parent)
    try:
        spec.loader.exec_module(m)
    finally:
        os.chdir(here)
    if not hasattr(m, "film"):
        raise SystemExit("edit.py must create an Edit called `film`")
    return m.film


def phone(film, out, mb):
    """A small copy for a phone or a chat."""
    from vlogkit.core import probe
    sec = probe(film)["seconds"]
    k = int(mb * 8000 / sec - 100)
    if k < 120:
        raise SystemExit(f"{sec / 60:.0f} minutes do not fit in {mb} MB")
    k = min(k, 5000, max(400, int(Path(film).stat().st_size * 8 / 1000 / sec)))      # never bigger than the film itself
    size = 1080 if k > 2500 else 720
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(film), "-vf", f"scale=-2:{size}:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "fast", "-b:v", f"{k}k", "-maxrate", f"{k * 2}k", "-bufsize", f"{k * 4}k", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out)])
    if r.returncode:
        raise SystemExit("The phone copy failed")
    n = Path(out).stat().st_size / 1e6
    print(out, f"{n:.1f} MB")
    if n > mb:
        raise SystemExit(f"That is over {mb:g} MB. Try --mb {mb * mb / n * .95:.0f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-p", "--project", default=".", help="project folder (default: here)")
    s = ap.add_subparsers(dest="do", required=True)
    add = lambda n, h: s.add_parser(n, help=h)
    add("doctor", "check what is installed")
    x = add("init", "start a project")
    x.add_argument("folder")
    x.add_argument("--name", default="Vlog")
    x.add_argument("--footage", nargs="*")
    add("inventory", "index all clips")
    add("sheets", "contact sheets of clips").add_argument("only", nargs="*")
    add("photos", "contact sheets of photos")
    x = add("transcribe", "write down what is said, word by word")
    x.add_argument("only", nargs="*")
    x.add_argument("--model", default="large-v3-turbo")
    x.add_argument("--language")
    add("read", "print a clip's transcript with times").add_argument("clip", nargs="+")
    add("find", "find a spoken line in all footage").add_argument("text", nargs="+")
    x = add("stills", "look at exact moments: CLIP@SECONDS ...")
    x.add_argument("at", nargs="+")
    x.add_argument("-o", "--out", default=".vlog/stills.jpg")
    x = add("look360", "see all directions of a 360 clip at one moment")
    x.add_argument("clip")
    x.add_argument("t", type=float)
    x = add("songs", "tempo, energy and drop-outs of every song")
    x.add_argument("--need", type=int, default=60, help="how many steady seconds you need")
    x = add("fill-gaps", "repair short drop-outs of a song")
    x.add_argument("song")
    x.add_argument("start", type=float)
    x.add_argument("end", type=float)
    add("plan", "list the edit and its mistakes, without rendering")
    x = add("render", "make the film")
    x.add_argument("--draft", action="store_true", help="540 lines, much faster")
    add("check", "measure a finished film").add_argument("film", nargs="?")
    x = add("review", "make the packet for strict reviewers")
    x.add_argument("film", nargs="?")
    x.add_argument("--draft", action="store_true")
    x = add("frames", "look at a film at given times: FILM M:SS ...")
    x.add_argument("film")
    x.add_argument("at", nargs="+")
    x.add_argument("-o", "--out", default="frames.jpg")
    add("run", "run your own script with vlogkit ready, for example for thumbnails").add_argument("script")
    x = add("phone", "small copy for a phone")
    x.add_argument("film")
    x.add_argument("--mb", type=float, default=28)
    a = ap.parse_args()
    if a.do == "doctor":
        return doctor()
    if a.do == "init":
        return init(a)
    if a.do == "run":
        import runpy
        f = Path(a.script).resolve()
        os.chdir(f.parent)
        sys.path.insert(0, str(f.parent))
        runpy.run_path(str(f), run_name="__main__")
        return 0
    if a.do == "phone":
        f = Path(a.film)
        return phone(f, f.with_name(f.stem + " phone.mp4"), a.mb)
    from vlogkit import Project, check, media, music, review, speech
    if a.do == "frames":
        sec = lambda q: sum(float(v) * 60 ** i for i, v in enumerate(reversed(q.split(":"))))
        return print(media.film_stills(a.film, [sec(q) for q in a.at], a.out))
    if a.do in ("plan", "render", "review"):
        e = load(a)
        if a.do == "plan":
            return 1 if e.plan() else 0
        if a.do == "render":
            f = e.render()
            return 1 if check.film(f, e.p) else 0
        return review.packet(e, a.film or e.p.root / "out" / f"{e.p.cfg['name']}{' draft' if e.p.draft else ''}.mp4")
    p = Project(a.project)
    if a.do == "check":
        return 1 if check.film(a.film or p.root / "out" / f"{p.cfg['name']}.mp4", p) else 0
    {"inventory": lambda: media.inventory(p), "sheets": lambda: media.sheets(p, a.only), "photos": lambda: media.photo_sheets(p),
     "transcribe": lambda: speech.transcribe(p, a.only, a.model, a.language), "read": lambda: [(print(f"== {p.clip(c)['id']}"), speech.transcript(p, p.clip(c)["id"])) for c in a.clip],
     "find": lambda: speech.search(p, " ".join(a.text)), "stills": lambda: print(media.stills(p, a.at, p.root / a.out)),
     "songs": lambda: music.report(p, a.need), "fill-gaps": lambda: music.fill_gaps(p, a.song, a.start, a.end),
     "look360": lambda: print(media.grid([(f"yaw {y}", media.grab(p, a.clip, a.t, 640, (y, 0, 100))) for y in range(-180, 180, 45)], p.work / "look360.jpg", 4, 640))}[a.do]()


if __name__ == "__main__":
    r = main()
    sys.exit(r if isinstance(r, int) else 0)
