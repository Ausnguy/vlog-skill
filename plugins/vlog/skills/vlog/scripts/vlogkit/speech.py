"""What was said, with a time for every word. Captions, cuts and music levels all use this."""
import json
import os
import re
from pathlib import Path

from .core import VlogError, clock, read_audio, say

ENDINGS = ".?!"
WEAK = set("and but or so because like the a an to of is it i we he she they if that with for you what in on at my our your".split())
RUDE = [(r"(?i)\bfuck", "f**k"), (r"(?i)\bshit", "sh*t"), (r"(?i)\bbitch", "b*tch")]


def transcribe(p, only=None, model="large-v3-turbo", language=None):
    """Write .vlog/words/<clip>.json = [[start, end, word, sure], ...] for every clip with sound."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise VlogError("faster-whisper is not installed. Run: python vlog.py doctor")
    todo = [r for r in p.clips.values() if r["audio"] and r["seconds"] > .8 and not words_file(p, r["id"]).exists()
            and (not only or any(o.lower() in r["id"].lower() for o in only))]
    if not todo:
        return say("Nothing left to transcribe")
    _nvidia_libraries()
    try:
        m = WhisperModel(model, device="cuda", compute_type="float16")
        list(m.transcribe(read_audio(todo[0]["file"], 16000, 1, seconds=2))[0])       # a broken CUDA setup only fails here
        say(f"{len(todo)} clips on the GPU")
    except Exception as e:
        say(f"No GPU ({str(e)[:80]}). Using the small model on the processor; names and quiet talk will be less exact.\n  With an NVIDIA card: python -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12")
        m = WhisperModel("small" if model == "large-v3-turbo" else model, device="cpu", compute_type="int8")
    for i, r in enumerate(todo, 1):
        seg, _ = m.transcribe(read_audio(r["file"], 16000, 1), language=language, vad_filter=True, word_timestamps=True, condition_on_previous_text=False)
        w = [[round(x.start, 2), round(x.end, 2), x.word.strip(), round(x.probability, 2)] for s in seg if s.no_speech_prob < .75 for x in (s.words or []) if x.word.strip()]
        words_file(p, r["id"]).write_text(json.dumps(w), encoding="utf8")
        say(f"  {i}/{len(todo)} {r['id']}: {len(w)} words")


def _nvidia_libraries():
    """Windows does not look inside pip packages for the graphics card libraries by itself."""
    if not hasattr(os, "add_dll_directory"):
        return
    import site
    for s in {*site.getsitepackages(), site.getusersitepackages()}:
        for d in Path(s).glob("nvidia/*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = f"{d}{os.pathsep}{os.environ['PATH']}"


def words_file(p, clip_id) -> Path:
    return p.work / "words" / f"{clip_id}.json"


_cache = {}


def words(p, clip_id):
    f = words_file(p, clip_id)
    if not f.exists():
        return []
    k = (str(f), f.stat().st_mtime)
    if k not in _cache:
        _cache[k] = json.loads(f.read_text(encoding="utf8"))
    return _cache[k]


def search(p, text):
    """Find a line anywhere in the footage."""
    want = re.sub(r"[^\w ]", "", text.lower()).split()
    if not want:
        raise VlogError("Nothing to search for")
    hits = 0
    for k in p.clips:
        W = words(p, k)
        flat = [re.sub(r"[^\w]", "", w[2].lower()) for w in W]
        for i in range(len(W) - len(want) + 1):
            if all(b.startswith(a) for a, b in zip(want, flat[i:])):
                say(f"{k} {W[i][0]:.2f}  ...{' '.join(w[2] for w in W[max(0, i - 6):i + len(want) + 12])}")
                hits += 1
    say(f"{hits} found")


def transcript(p, clip_id):
    """Readable text with times; '?' marks words the model was not sure about."""
    line, last = [], None
    for a, b, w, s in words(p, clip_id):
        if line and (a - last > .9 or len(line) > 16):
            say("  " + " ".join(line))
            line = []
        if not line:
            line.append(f"[{a:7.2f} | {clock(a)}]")
        line.append(w + ("?" if s < .5 else ""))
        last = b
    if line:
        say("  " + " ".join(line))


def quote(p, clip_id, a, b, pre=.12, post=.20):
    """In and out points around the words between a and b, with a breath on both sides.
    Never lands inside a word, and warns when the line is cut before it is finished."""
    W = words(p, clip_id)
    I = [i for i, w in enumerate(W) if w[0] >= a - .15 and w[1] <= b + .15]
    if not I:
        near = " ".join(w[2] for w in W if a - 4 < w[0] < b + 4) or "no speech there"
        raise VlogError(f"No words in {clip_id} between {a} and {b}. Nearby: {near}")
    while len(I) > 1 and W[I[0]][0] < a and W[I[0]][2][-1] in ENDINGS:      # the last word of the sentence before
        I.pop(0)
    i, j = I[0], I[-1]
    t0 = max(0, W[i][0] - pre, W[i - 1][1] + .02 if i else 0)
    t1 = W[j][1] + post
    warn = None
    if j + 1 < len(W):
        t1 = min(t1, max(W[j][1] + .05, W[j + 1][0] - .03))
        gap = W[j + 1][0] - W[j][1]
        if W[j][2][-1:] not in ENDINGS and (gap < .25 or W[j][2].lower().strip(",") in WEAK):
            warn = f"{clip_id} {b}: the line goes on: \"{W[j][2]} | {' '.join(w[2] for w in W[j + 1:j + 5])}\""
    return round(t0, 3), round(t1, 3), W[i:j + 1], warn


def caption_lines(W, t0, limit=34):
    """Group words into caption lines that break where people breathe. Times are relative to t0."""
    lines, cur = [], []
    for w in W:
        n = sum(len(x[2]) + 1 for x in cur)
        if cur and (w[0] - cur[-1][1] > .7 or n + len(w[2]) > limit or cur[-1][2][-1] in ENDINGS and n > 9 or cur[-1][2][-1] == "," and n > 22):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    for i in range(len(lines) - 1):               # do not end a line on a small word that belongs to the next one
        while len(lines[i]) > 2 and lines[i][-1][2].lower() in WEAK and lines[i + 1][0][0] - lines[i][-1][1] < .5:
            lines[i + 1].insert(0, lines[i].pop())
    out = []
    for i, c in enumerate(lines):
        end = c[-1][1] + .35
        if i + 1 < len(lines):
            end = min(end, lines[i + 1][0][0] - .03)
        out.append((round(c[0][0] - t0, 3), round(max(end, c[0][0] + .4) - t0, 3), " ".join(w[2] for w in c)))
    return out


def tidy(p, text):
    """Fix names from vlog.json, drop fillers and doubled words, soften swearing if asked."""
    for a, b in p.cfg["corrections"].items():
        text = re.sub(rf"(?i)\b{re.escape(a)}\b", b, text)
    text = re.sub(r"(?i)\b(um|uh|erm),? ?", "", text)
    text = re.sub(r"(?i)\b(\w+)( \1\b)+", r"\1", text)
    if p.cfg["censor"]:
        for a, b in RUDE:
            text = re.sub(a, b, text)
    return text.strip()
