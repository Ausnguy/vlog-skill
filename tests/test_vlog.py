"""Builds a small vlog from generated clips and songs and measures the result. Needs no footage, no models and no internet.
Run:  python tests/test_vlog.py        (or: pytest tests)"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins/vlog/skills/vlog/scripts"))
from vlogkit import Edit, Project, check, media, music, review, speech, thumbs, transitions  # noqa: E402
from vlogkit.core import VlogError, read_audio, read_frames  # noqa: E402

RATE = 48000


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


def wav(path, x):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", str(path)], input=x.astype(np.float32).tobytes(), check=True)


def beat_song(seconds, bpm, hole=None):
    t = np.arange(int(seconds * RATE)) / RATE
    b = 60 / bpm
    ph = t % b
    x = .8 * np.sin(2 * np.pi * 55 * ph) * np.exp(-ph * 16) + .12 * np.sin(2 * np.pi * 220 * t) + .10 * np.sin(2 * np.pi * 277 * t)
    x += .4 * np.sin(2 * np.pi * 45 * (t % (4 * b))) * np.exp(-(t % (4 * b)) * 10)
    if hole:
        x[int(hole[0] * RATE):int(hole[1] * RATE)] *= .01
    return x


def make(folder):
    foot = folder / "footage"
    for d in (foot, folder / "songs"):
        d.mkdir(parents=True)
    tone = lambda f: ["-f", "lavfi", "-i", f"sine=frequency={f}:sample_rate=48000"]
    enc = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30000/1001:d=20", *tone(300), *enc, foot / "TALK1.mp4")
    ff("-f", "lavfi", "-i", "testsrc=s=1920x1080:r=60000/1001:d=20", *tone(500), *enc, foot / "VIEW1.mp4")
    ff("-f", "lavfi", "-i", "mandelbrot=s=1280x720:r=25", "-t", "14", *enc[:-1], foot / "VIEW2.mov")
    ff("-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=8", *tone(400), *enc, foot / "PHONE.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=s=720x720:r=30:d=5", "-f", "lavfi", "-i", "testsrc=s=720x720:r=30:d=5", *tone(350), "-map", "0:v", "-map", "1:v", "-map", "2:a", *enc, foot / "ROUND.mp4")
    for i in range(6):
        ff("-f", "lavfi", "-i", f"color=c=0x{40 + i * 30:02x}5080:s=900x{'1200' if i % 2 else '600'}", "-frames:v", "1", foot / f"photo{i}.jpg")
    wav(folder / "songs" / "calm.wav", beat_song(60, 120))
    wav(folder / "songs" / "loud.wav", beat_song(60, 96))
    wav(folder / "songs" / "holes.wav", beat_song(60, 100, (20, 21.5)))
    (folder / "vlog.json").write_text(json.dumps({"name": "Test", "width": 640, "height": 360, "corrections": {"sem": "Sam"}}), encoding="utf8")
    p = Project(folder)
    media.inventory(p)
    line = "Hey this is the start of our trip, and it is going to be good. Sem says we should fucking go now. Okay let us see"
    w, t = [], 1.0
    for s in line.split():
        w.append([round(t, 2), round(t + .22, 2), s, .9])
        t += .3 + (.6 if s[-1] in ".," else 0)
    speech.words_file(p, "TALK1").write_text(json.dumps(w), encoding="utf8")
    return p, w


def fails(fn, text):
    try:
        fn()
    except VlogError as e:
        assert text in str(e), f"wrong message: {e}"
    else:
        raise AssertionError(f"should have failed with '{text}'")


def test_everything():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        p, W = make(Path(tmp) / "trip")
        end = lambda word: next(w[1] for w in W if w[2] == word)
        assert p.clip("ROUND")["view360"] and p.clip("PHONE")["h"] == 1280

        # songs
        S = music.songs(p)
        assert abs(S["calm"]["bpm"] - 120) < .3 and abs(S["loud"]["bpm"] - 96) < .3, (S["calm"]["bpm"], S["loud"]["bpm"])
        assert music.gaps(S["holes"]["level"]) and not music.gaps(S["calm"]["level"])
        g = music.gaps(S["holes"]["level"])[0]
        assert abs(g[0] - 20) < .6 and abs(g[1] - 21.5) < .6
        assert music.fill_gaps(p, "holes", 10, 30)
        assert not music.gaps(music.songs(p)["holes_filled"]["level"])

        # words
        a, b, got, warn = speech.quote(p, "TALK1", 1.0, end("good."))
        assert got[0][2] == "Hey" and got[-1][2] == "good." and b > end("good.") and not warn
        assert speech.quote(p, "TALK1", 1.0, end("start"))[3], "a line cut in the middle must be reported"
        fails(lambda: speech.quote(p, "TALK1", 15, 16), "No words")
        assert speech.tidy(p, "um Sem says fucking go go now") == "Sam says f**king go now"

        # transitions keep size and count, and start and end on the right picture
        A = [np.full((90, 160, 3), 40, np.uint8)] * 12
        B = [np.full((90, 160, 3), 210, np.uint8)] * 12
        mask = np.zeros((90, 160), np.uint8)
        mask[20:60, 40:120] = 255
        for k in transitions.KINDS:
            f = transitions.compose(k, A, B, mask)
            assert len(f) == 12 and f[0].shape == (90, 160, 3) and f[0].mean() < 80 and f[-1].mean() > 170, k

        # a film that uses every command
        e = Edit(p)
        e.song("calm", at=4)
        e.title("DAY 1", "VIEW1", 3, beats=4, sub="THE START", depth=False)
        e.place("DAY 1", "TESTVILLE", "80 FT")
        e.say("TALK1", 1.0, end("trip,"), grade="city")
        e.shot("VIEW1", 2, beats=3)
        e.montage([("VIEW1", 6), ("VIEW2", 1), ("PHONE", 1), ("VIEW1", 9)], beats=2)
        e.meet("TALK1", 1.0, 2.2, end("good."), "SAM", "Planned the whole trip", outline=[(.4, .3), (.6, .3), (.6, .9), (.4, .9)])
        e.meet_group("VIEW1", 10, 11, 12, [("ANA", "Drives", (.3, .5), "left"), ("BEN", "Sleeps", (.7, .5), "right")], hold=1.2)
        e.photos([f"photo{i}" for i in range(6)], each=.2)
        e.prints(["photo0", "photo1"], secs=2)
        e.shot("VIEW2", 3, secs=1.5, speed=.5, steady=True, tr="melt")
        e.song("loud", at=8)
        e.title("DAY 2", "photo2", secs=2, depth=False)
        e.shot("ROUND", .5, secs=1.4, view=[(0, 0, 0, 95), (1, 40, 5, 90)])
        e.ride("VIEW1", [(1, 3, 2), (3, 15, 4)], tr="dive")
        e.count(1, 2, 3, dt=-3).word("HALF WAY", secs=1.5, dt=-2).picture("photo3", secs=1.5, dt=-1.6)
        e.land(20)
        e.cover("TALK1", 1.0, end("good."), [("VIEW1", 4), ("VIEW2", 2, {"tr": "dissolve"})])
        e.sfx("ding", -1).sfx("thud", -.5).wind(3, -3)
        e.black(.4)
        e.end_song(1)
        fails(lambda: e.shot("VIEW1", 19, secs=5), "ends at")
        fails(lambda: e.shot("NOPE", 1, secs=1), "was not found")
        fails(lambda: e.shot("ROUND", 1, secs=1), "360")
        fails(lambda: e.shot("VIEW1", 1, secs=1, tr="bounce"), "unknown transition")
        assert abs(e.segs[1 - 1]["n"] / p.fps - 2.0) < .12, "four beats at 120 bpm are two seconds"
        e.plan()
        film = e.render()
        n = sum(1 for _ in read_frames(film, 64, 36))
        assert n == sum(s["n"] for s in e.segs), "every frame must be in the film"
        bad = [b for b in check.film(film, p) if "music" not in b]
        assert not bad, bad
        assert abs(len(read_audio(film, 8000, 1)) / 8000 - n / p.fps) < .1, "sound and picture must be equally long"
        M = np.load(p.cache / "music_level.npy")
        assert np.percentile(M[8:-12], 5) > -36, "the song must never sink away"
        d = review.packet(e, film)
        assert (d / "shotlist.txt").exists() and list(d.glob("frames_*.jpg")) and list(d.glob("transitions_*.jpg"))
        assert "{{" not in (d / "brief-story.md").read_text(encoding="utf8")

        # a second render reuses every shot
        before = {f: f.stat().st_mtime for f in p.cache.glob("*.mp4")}
        e.render()
        assert before == {f: f.stat().st_mtime for f in p.cache.glob("*.mp4")}

        # thumbnails
        t = p.root / "out"
        thumbs.still(e, "TALK1", 3, "oh no", t / "a.jpg")
        thumbs.title_card(e, "VIEW1", 4, "DAY 1", t / "b.jpg", outline=[(.4, .3), (.6, .3), (.6, .9), (.4, .9)], letterbox=True)
        thumbs.words(e, "VIEW1", 5, "we tried.", t / "c.jpg")
        thumbs.mock(p, [(t / "a.jpg", "one"), (t / "b.jpg", "two")], [(t / "c.jpg", "somebody else")], t / "mock.jpg")
        assert all((t / f).stat().st_size < 2e6 for f in ("a.jpg", "b.jpg", "c.jpg", "mock.jpg"))

        # the plan catches the mistakes this kit was built to avoid
        q = Edit(p)
        for s in ("holes", "calm", "loud"):
            q.song(s, at=18)
            q.say("TALK1", 1.0, end("start"))
            q.shot("VIEW1", 2, secs=.4)
        q.place("A", "B")
        q.meet("TALK1", 1.0, 2.2, end("good."), "SAM", "x", outline=[(0, 0), (1, 0), (1, 1)])
        notes = " ".join(q.plan())
        for want in ("goes on", "too short", "drops out", "plays for only", "a tag is on screen"):
            assert want in notes, f"plan() should have mentioned: {want}"


if __name__ == "__main__":
    test_everything()
    print("\nAll tests passed")
