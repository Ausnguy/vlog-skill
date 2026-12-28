"""Project settings, ffmpeg plumbing and fonts. Everything else in vlogkit builds on this file."""
import concurrent.futures as cf
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from fractions import Fraction
from pathlib import Path

import numpy as np

VIDEO = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".insv"}
PHOTO = {".jpg", ".jpeg", ".png", ".heic", ".webp"}
AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".opus"}
COLOR = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]

DEFAULTS = {
    "name": "Vlog",
    "width": 2560,
    "height": 1440,
    "fps": "30000/1001",
    "footage": ["footage"],
    "songs": "songs",
    "sfx": "sfx",
    "accent": "#FF6A1A",
    "fonts": {"display": None, "text": None, "caption": None},
    "caption_size": 0.082,
    "censor": True,
    "corrections": {},
    "tempo": {},
    "loudness": -14.0,
}


class VlogError(SystemExit):
    """A mistake in the edit, explained in one line instead of a traceback."""


def run(cmd, **kw):
    """Run a command quietly. Raises with the real ffmpeg message when it fails."""
    p = subprocess.run([str(c) for c in cmd], capture_output=True, **kw)
    if p.returncode:
        err = p.stderr if isinstance(p.stderr, str) else p.stderr.decode("utf8", "replace")
        raise RuntimeError(f"{Path(str(cmd[0])).name} failed: {err.strip()[-900:]}")
    return p.stdout


_locks, _guard = {}, threading.Lock()


def lock(name):
    """One lock per name: two shots that need the same file make it once instead of fighting over it."""
    with _guard:
        return _locks.setdefault(str(name), threading.RLock())


def single(fn):
    """Decorator: only one call of this function at a time. The second caller then finds the finished file."""
    @functools.wraps(fn)
    def inner(*a, **k):
        with lock(fn.__qualname__):
            return fn(*a, **k)
    return inner


def key(*parts):
    return hashlib.md5(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:14]


def parallel(fn, items, workers=6):
    items = list(items)
    if not items:
        return []
    with cf.ThreadPoolExecutor(min(workers, len(items))) as ex:
        return list(ex.map(fn, items))


@functools.lru_cache(None)
def has_filter(name):
    out = run(["ffmpeg", "-hide_banner", "-filters"], text=True, encoding="utf8", errors="replace")
    return any(line.split()[1:2] == [name] for line in out.splitlines())


@functools.lru_cache(None)
def has_nvenc():
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.2", "-c:v", "h264_nvenc",
                        "-f", "null", "-"], capture_output=True)
    return p.returncode == 0


def encoder(quality="part"):
    """Encoder flags. 'part' is a near-lossless in-between file, 'final' is what people watch."""
    q = {"part": 14, "final": 19}[quality]
    if has_nvenc():
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(q), "-b:v", "0", "-g", "60", "-bf", "2"]
    return ["-c:v", "libx264", "-preset", "veryfast" if quality == "part" else "medium", "-crf", str(q), "-g", "60"]


def probe(path):
    """Length, size, frame rate and colour of one file."""
    j = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
    vs = [s for s in j["streams"] if s["codec_type"] == "video" and s.get("disposition", {}).get("attached_pic", 0) == 0]
    out = {"file": str(Path(path).resolve().as_posix()), "id": Path(path).stem,
           "seconds": float(j["format"].get("duration", 0) or 0),
           "made": j["format"].get("tags", {}).get("creation_time"),
           "audio": any(s["codec_type"] == "audio" for s in j["streams"]), "streams": len(vs)}
    if vs:
        v = vs[0]
        w, h = v["width"], v["height"]
        turn = next((abs(int(d["rotation"])) for d in v.get("side_data_list", []) if "rotation" in d), 0)
        if turn % 180 == 90:
            w, h = h, w
        rate = Fraction(v.get("avg_frame_rate") or "0") if v.get("avg_frame_rate", "0/0") != "0/0" else Fraction(30)
        out.update(w=w, h=h, fps=round(float(rate), 3), codec=v["codec_name"],
                   hdr=v.get("color_transfer") in ("arib-std-b67", "smpte2084"),
                   view360=len(vs) == 2 and w == h or Path(path).suffix.lower() == ".insv")
    return out


class Project:
    """One vlog: a folder with vlog.json, your footage and an edit.py."""

    def __init__(self, root=".", draft=None):
        self.root = Path(root).resolve()
        cfg = self.root / "vlog.json"
        if not cfg.exists():
            raise VlogError(f"No vlog.json in {self.root}. Run: python vlog.py init")
        user = json.loads(cfg.read_text(encoding="utf8"))
        unknown = set(user) - set(DEFAULTS)
        if unknown:
            raise VlogError(f"Unknown setting in vlog.json: {', '.join(sorted(unknown))}")
        self.cfg = {**DEFAULTS, **user, "fonts": {**DEFAULTS["fonts"], **user.get("fonts", {})}}
        self.draft = bool(int(os.environ.get("VLOG_DRAFT", "0"))) if draft is None else draft
        self.W, self.H = int(self.cfg["width"]), int(self.cfg["height"])
        if self.draft:
            self.W, self.H = round(540 * self.W / self.H / 2) * 2, 540
        if self.W % 2 or self.H % 2:
            raise VlogError("width and height must be even numbers")
        self.rate = Fraction(self.cfg["fps"])
        self.fps = float(self.rate)
        self.fr = f"{self.rate.numerator}/{self.rate.denominator}"
        self.work = self.root / ".vlog"
        self.cache = self.work / ("draft" if self.draft else "full")
        for d in (self.cache, self.work / "words", self.work / "audio", self.root / "out"):
            d.mkdir(parents=True, exist_ok=True)
        self._clips = None

    # ---- time is always counted in whole frames, so nothing drifts
    def frames(self, seconds):
        return max(1, round(seconds * self.fps))

    def u(self, x):
        """A size given for a 1440-line picture, scaled to this one."""
        return max(1, round(x * self.H / 1440))

    # ---- clips
    @property
    def clips(self):
        if self._clips is None:
            f = self.work / "clips.json"
            if not f.exists():
                raise VlogError("Footage is not indexed yet. Run: python vlog.py inventory")
            self._clips = json.loads(f.read_text(encoding="utf8"))
        return self._clips

    def clip(self, name):
        """Find a clip by its file name without the ending, or by any unique part of it."""
        name = str(name)
        if name in self.clips:
            return self.clips[name]
        hits = [k for k in self.clips if name.lower() in k.lower()]
        if len(hits) == 1:
            return self.clips[hits[0]]
        raise VlogError(f"Clip '{name}' " + ("was not found" if not hits else f"matches several: {', '.join(hits[:6])}"))

    def photo(self, name):
        p = Path(name)
        for c in (p, self.root / p):
            if c.is_file():
                return c
        for d in self.cfg["footage"]:
            hits = [f for f in (self.root / d).rglob("*") if f.suffix.lower() in PHOTO and f.stem == str(name)]
            if hits:
                return hits[0]
        raise VlogError(f"Photo '{name}' was not found")

    # ---- fonts
    def font(self, role, size):
        from PIL import ImageFont
        path, variation = find_font(role, self.cfg["fonts"].get(role))
        f = ImageFont.truetype(path, max(6, int(size)))
        if variation:
            try:
                f.set_variation_by_name(variation)
            except OSError:
                pass
        return f

    @property
    def accent(self):
        h = self.cfg["accent"].lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


FONT_CHOICES = {      # first one that exists wins: Windows, macOS, Linux
    "display": [("bahnschrift.ttf", "Bold Condensed"), ("Impact.ttf", None), ("BarlowCondensed-Bold.ttf", None),
                ("OpenSans-CondBold.ttf", None), ("DejaVuSansCondensed-Bold.ttf", None), ("LiberationSansNarrow-Bold.ttf", None)],
    "text": [("bahnschrift.ttf", "SemiBold SemiCondensed"), ("HelveticaNeue.ttc", None), ("Arial Bold.ttf", None),
             ("arialbd.ttf", None), ("DejaVuSans-Bold.ttf", None), ("LiberationSans-Bold.ttf", None)],
}
FONT_CHOICES["caption"] = FONT_CHOICES["text"]
FONT_DIRS = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
             Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts",
             Path("/usr/share/fonts"), Path.home() / ".fonts", Path.home() / ".local/share/fonts"]


@functools.lru_cache(None)
def _font_index():
    return {f.name.lower(): str(f) for d in FONT_DIRS if d.exists() for f in d.rglob("*") if f.suffix.lower() in (".ttf", ".otf", ".ttc")}


@functools.lru_cache(None)
def find_font(role, chosen=None):
    """(file, variation) for a role. `chosen` may be a file path, a file name, or 'name.ttf:Variation'."""
    if chosen:
        name, _, var = chosen.partition(":") if not (len(chosen) > 1 and chosen[1] == ":") else (chosen, "", "")
        path = name if Path(name).is_file() else _font_index().get(Path(name).name.lower())
        if not path:
            raise VlogError(f"Font '{chosen}' was not found")
        return path, var or None
    for name, var in FONT_CHOICES[role]:
        if name.lower() in _font_index():
            return _font_index()[name.lower()], var
    raise VlogError("No usable font found. Set one in vlog.json, for example \"fonts\": {\"display\": \"MyFont-Bold.ttf\"}")


# ---------------------------------------------------------------- pictures in and out
def read_frames(path, w, h, n=None, start=0.0, vf=""):
    """Yield RGB frames. Colours are converted with bt709 both ways so nothing shifts."""
    f = (vf + "," if vf else "") + f"scale={w}:{h}:in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24"
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{start:.4f}"] if start > 0 else []) + ["-i", str(path), "-map", "0:v:0", "-vf", f]
    cmd += (["-frames:v", str(n)] if n else []) + ["-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = w * h * 3
    try:
        while True:
            b = p.stdout.read(size)
            if len(b) < size:
                break
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def write_frames(path, frames, w, h, fr, alpha=False):
    """Write a generator of RGB (or RGBA) pictures to a file. The file only appears when it is complete."""
    path = Path(path)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.part{path.suffix}")
    if alpha:
        out = ["-c:v", "qtrle", "-pix_fmt", "argb"]
    else:
        out = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"] + encoder("part") + COLOR
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba" if alpha else "rgb24", "-s", f"{w}x{h}",
                          "-r", fr, "-i", "-"] + out + [str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in frames:
            p.stdin.write(np.asarray(f, np.uint8).tobytes())
        p.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    err = p.stderr.read().decode("utf8", "replace")
    if p.wait():
        raise RuntimeError(f"Could not write {path.name}: {err[-600:]}")
    os.replace(tmp, path)
    return path


def read_audio(path, rate=48000, channels=2, start=0.0, seconds=None, af=""):
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{start:.4f}"] if start > 0 else []) + (["-t", f"{seconds:.4f}"] if seconds else [])
    cmd += ["-i", str(path), "-map", "0:a:0", "-vn"] + (["-af", af] if af else []) + ["-ar", str(rate), "-ac", str(channels), "-f", "f32le", "-"]
    x = np.frombuffer(run(cmd), np.float32)
    return x.reshape(-1, channels) if channels > 1 else x


def clock(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def require(*tools):
    missing = [t for t in tools if not shutil.which(t)]
    if missing:
        raise VlogError(f"Missing: {', '.join(missing)}. Run: python vlog.py doctor")


def say(*a):
    print(*a, flush=True, file=sys.stdout)
