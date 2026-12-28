"""Two checks. plan(): mistakes that show in the edit itself. film(): mistakes that show in the finished file."""
import json
import re
import subprocess
from pathlib import Path

import numpy as np

from . import music
from .core import VlogError, clock, read_audio, say


def plan(e):
    p, t, notes = e.p, 0, list(e.warnings)
    say(f"{len(e.segs)} shots, {clock(e.T)}")
    cuts = moves = 0
    where = []
    for i, s in enumerate(e.segs):
        a, d = t / p.fps, s["n"] / p.fps
        name = s.get("label") or f"{s['clip']} @{s['t']:.1f}" + (f" x{s['speed']:g}" if s["speed"] != 1 else "")
        say(f"{i + 1:4d} {clock(a)} {d:5.1f}s  {name}{'  talk' if s['audio'] and s['audio'].get('talk') else ''}{'  <' + s['tr'] + '>' if s['tr'] else ''}")
        where.append((a, a + d, s))
        cuts, moves = cuts + (i > 0), moves + bool(s["tr"])
        if d < .8 and not s.get("label") and not (s["audio"] and s["audio"].get("talk")):
            notes.append(f"{clock(a)} {name}: only {d:.1f}s, too short to take in")
        t += s["n"]
    if cuts > 6 and moves > cuts * .4:
        notes.append(f"{moves} of {cuts} cuts have a transition. Most cuts should be clean; keep transitions for changes of place or time")
    end = e.T
    for i, c in enumerate(e.cues):
        t0, t1 = max(0, c["t0"]), min(end, c["t1"] if c["t1"] is not None else end)
        a, b = max(0, c["off"] + t0 - c["t0"]), c["off"] + t1 - c["t0"]
        say(f"  song {c['song']}: {clock(t0)} to {clock(t1)}, plays {clock(a)} to {clock(b)} of it")
        if t1 - t0 < 20 and len(e.cues) > 2:
            notes.append(f"{clock(t0)} {c['song']} plays for only {t1 - t0:.0f}s. Quick song changes feel scattered; let one song carry the chapter")
        if b > c["len"] + .5:
            notes.append(f"{clock(t1)} {c['song']} runs out {b - c['len']:.0f}s before the chapter ends")
        g = [x for x in music.gaps(music.songs(p)[c["song"]]["level"], a, min(b, c["len"])) if x[1] - x[0] >= .5]
        if g:
            notes.append(f"{c['song']} itself drops out at " + ", ".join(clock(max(0, t0 + x[0] - a)) for x in g[:6]) + (f" and {len(g) - 6} more" if len(g) > 6 else "") + ". It will sound like the edit cut the music. Start at a steadier part, use fill-gaps, or pick another song")
        if i + 1 < len(e.cues) and c["t1"] is not None and e.cues[i + 1]["t0"] - c["t1"] > .3:
            notes.append(f"{clock(c['t1'])}: {e.cues[i + 1]['t0'] - c['t1']:.1f}s without music between two songs")
    if len(e.cues) > 1 and end / len(e.cues) < 30:
        notes.append(f"{len(e.cues)} songs in {clock(end)}. Aim for one per chapter")
    C = sorted(e.caps)
    for x, y in zip(C, C[1:]):
        if y[0] < x[1] - .05:
            notes.append(f"{clock(y[0])}: two captions at once: \"{x[2]}\" and \"{y[2]}\"")
    for a, b, s in where:
        if s.get("meet"):
            for o in e.overlays:
                if o["t"] < b - .1 and o["t"] + o["n"] / p.fps > a + .1 and o["y"] < .3 and o["x"] < .3:
                    notes.append(f"{clock(a)}: a tag is on screen during {s['meet']}'s introduction. Start it afterwards")
    if len(e.fx) > end / 12 + 3:
        notes.append(f"{len(e.fx)} sound effects in {clock(end)}. Keep only the ones that mean something")
    say("\nNothing to fix" if not notes else f"\n{len(notes)} to look at:")
    for n in notes:
        say("  -", n)
    return notes


def film(path, p=None):
    """Measure a finished film. Returns the list of problems."""
    path = Path(path)
    if not path.exists():
        raise VlogError(f"{path} does not exist")
    bad = []
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], capture_output=True, text=True).stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    sec = float(j["format"]["duration"])
    say(f"{path.name}: {clock(sec)}, {v['width']}x{v['height']}, {v['codec_name']}, {path.stat().st_size / 1e6:.0f} MB")
    pts = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.replace(",", " ").split()
    q = sorted(int(x) for x in pts if x.lstrip("-").isdigit())
    steps = {y - x for x, y in zip(q, q[1:])}
    say(f"  {len(q)} frames, {'one steady step' if len(steps) == 1 else f'UNEVEN steps {sorted(steps)[:5]}'}")
    if len(steps) > 1:
        bad.append("frames are not evenly spaced: motion will stutter")
    if not a:
        return bad + ["there is no sound"]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vf", "scale=320:-2,blackdetect=d=1.2:pix_th=.06", "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], capture_output=True, text=True, encoding="utf8", errors="replace").stderr
    err = [l for l in r.splitlines() if re.search(r"(?i)\b(error|invalid|corrupt)", l)]
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
    peak = re.findall(r"Peak:\s+(-?[\d.]+)", r)
    if err:
        bad.append(f"the file has decoding errors: {err[0][:120]}")
    if lufs:
        say(f"  loudness {lufs[-1]} LUFS, peak {peak[-1] if peak else '?'} dBFS")
        if abs(float(lufs[-1]) + 14) > 1.5:
            bad.append(f"loudness is {lufs[-1]} LUFS; YouTube plays at -14")
        if peak and float(peak[-1]) > -1:
            bad.append(f"peak is {peak[-1]} dBFS: it can crackle after upload. Keep it under -1")
    for x, d in re.findall(r"black_start:([\d.]+).*?black_duration:([\d.]+)", r):
        if float(x) > .5 and float(x) + float(d) < sec - 1:
            bad.append(f"{clock(float(x))}: {float(d):.1f}s of black")
    y = read_audio(path, 8000, 1)
    L = 20 * np.log10(np.sqrt((y[:len(y) // 2000 * 2000].reshape(-1, 2000) ** 2).mean(1)) + 1e-6)
    hole = [i for i in range(4, len(L) - 6) if L[i] < -42]
    if hole:
        g = [hole[0]] + [x for w, x in zip(hole, hole[1:]) if x - w > 2]
        bad.append("almost silent at " + ", ".join(clock(i / 4) for i in g[:8]))
    m = p.cache / "music_level.npy" if p else None
    if m is not None and m.exists():
        M = np.load(m)
        if abs(len(M) / 4 - sec) < 1.5 and len(M) > 40:          # only when it belongs to this film
            K = np.convolve(np.pad(M, 2, mode="edge"), np.ones(5) / 5, "valid")
            low = [i for i in range(8, len(K) - 14) if K[i] < -36]
            if low:
                g = [low[0]] + [x for w, x in zip(low, low[1:]) if x - w > 4]
                bad.append("the music nearly disappears at " + ", ".join(clock(i / 4) for i in g[:8]))
            say(f"  music stays between {np.percentile(K, 5):.0f} and {np.percentile(K, 95):.0f} dB")
    say("  no problems found" if not bad else f"  {len(bad)} to fix:")
    for b in bad:
        say("   -", b)
    return bad
