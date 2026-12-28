"""The edit itself. An edit.py file calls these in story order; every call adds to the end of the film."""
import json

from . import graphics as G
from . import music, speech
from .core import Project, VlogError, clock, say as echo
from .look import GRADES
from .transitions import KINDS

LOOK = ("grade", "zoom", "at", "lift", "fit", "steady", "view")


class Edit:
    def __init__(self, project=".", grade="cold", draft=None):
        self.p = project if isinstance(project, Project) else Project(project, draft)
        self.grade = grade
        self.segs, self.cues, self.caps, self.talk, self.fx, self.overlays = [], [], [], [], [], []
        self.warnings, self._tag, self._frames = [], None, 0

    # ---------------------------------------------------------------- time
    @property
    def T(self):
        """Seconds on the timeline so far."""
        return self._frames / self.p.fps

    def _len(self, secs=None, beats=None):
        """Frames for a shot. With beats, the end lands exactly on the song's beat."""
        if beats is None:
            if not secs or secs <= 0:
                raise VlogError(f"{clock(self.T)}: give secs= or beats=")
            return self.p.frames(secs)
        c = self.cues[-1] if self.cues else None
        if not c or c["t1"] is not None:
            raise VlogError(f"{clock(self.T)}: beats= needs a song that is playing")
        b, now = c["beat"], self.T - c["t0"] + c["off"]
        k = round((now - c["first"]) / b) + beats
        end = c["t0"] + c["first"] + k * b - c["off"]
        return max(4, round(end * self.p.fps) - self._frames)

    def _add(self, n, audio=None, tr=None, h=None, **s):
        if tr and tr not in KINDS:
            raise VlogError(f"{clock(self.T)}: unknown transition '{tr}'. Use one of: {', '.join(KINDS)}")
        if tr and not self.segs:
            tr = None
        self.segs.append({"n": int(n), "audio": audio, "tr": tr, "h": h, **s})
        self._frames += int(n)
        return self

    def _clip(self, clip, t, n, speed=1.0, audio=None, tr=None, h=None, **look):
        r = self.p.clip(clip)
        bad = set(look) - set(LOOK)
        if bad:
            raise VlogError(f"{clock(self.T)}: unknown option {', '.join(sorted(bad))}")
        g = look.setdefault("grade", self.grade)
        if g not in GRADES and "=" not in str(g):
            raise VlogError(f"{clock(self.T)}: unknown grade '{g}'. Use one of: {', '.join(GRADES)}")
        if r.get("view360") and "view" not in look:
            raise VlogError(f"{r['id']} is 360 footage: give view=(yaw, pitch, field of view)")
        end = t + n / self.p.fps * speed
        if t < 0 or end > r["seconds"] + .12:
            raise VlogError(f"{clock(self.T)}: {r['id']} ends at {r['seconds']:.1f}s but the shot runs {t:.1f} to {end:.1f}")
        if not self.segs:
            tr = None
        return self._add(n, audio, tr, h, clip=r["id"], t=round(t, 4), speed=speed, **look)

    @staticmethod
    def _split(k):
        """Separate transition options from look options."""
        return {q: k.pop(q) for q in ("tr", "h") if q in k}, k

    # ---------------------------------------------------------------- people talking
    def _speech(self, clip, a, b, pre, post, captions):
        r = self.p.clip(clip)
        t0, t1, W, warn = speech.quote(self.p, r["id"], a, b, pre, post)
        t1 = min(t1, r["seconds"] - .02)
        if warn:
            self.warnings.append(f"{clock(self.T)} {warn}")
        n = self.p.frames(t1 - t0)
        self._caption(W, t0, n / self.p.fps, captions)
        return r["id"], t0, n

    def _caption(self, W, t0, length, captions=True):
        base = self.T
        self.talk += [(base + w[0] - t0, base + w[1] - t0) for w in W]
        if captions is False:
            return
        lines = [(x - t0, y - t0, s) for x, y, s in captions] if isinstance(captions, (list, tuple)) else speech.caption_lines(W, t0)
        for x, y, s in lines:
            s = speech.tidy(self.p, s)
            x, y = max(0, x), min(length, y)
            if s and y - x > .12:
                self.caps.append((round(base + x, 3), round(base + y, 3), s))

    def say(self, clip, a, b, pre=.12, post=.20, captions=True, gain=1.0, **k):
        """Somebody talks on camera. a and b are times of the first and last word; whole words are kept, with a breath.
        captions: True, False, or your own [(start, end, text)] in clip time."""
        id_, t, n = self._speech(clip, a, b, pre, post, captions)
        tr, look = self._split(k)
        return self._clip(id_, t, n, audio=dict(clip=id_, t=t, talk=True, gain=gain), **tr, **look)

    def cover(self, clip, a, b, shots, pre=.12, post=.20, captions=True, gain=1.0):
        """The voice from one clip over other pictures. shots = [(clip, time), (clip, time, {options})...]"""
        id_, t, n = self._speech(clip, a, b, pre, post, captions)
        cuts = [round(n * i / len(shots)) for i in range(len(shots) + 1)]
        for i, s in enumerate(shots):
            tr, look = self._split(dict(s[2]) if len(s) > 2 else {})
            m = cuts[i + 1] - cuts[i]
            self._clip(s[0], s[1], m, look.pop("speed", 1.0), dict(clip=id_, t=t + cuts[i] / self.p.fps, talk=True, gain=gain), **tr, **look)
        return self

    # ---------------------------------------------------------------- pictures
    def shot(self, clip, t, secs=None, beats=None, speed=1.0, sound=.5, **k):
        """A picture without talk. sound = how much of its own sound to keep (0 to 1)."""
        tr, look = self._split(k)
        id_ = self.p.clip(clip)["id"]
        return self._clip(id_, t, self._len(secs, beats), speed, dict(clip=id_, t=t, speed=speed, talk=False, gain=sound) if sound else None, **tr, **look)

    def montage(self, shots, beats=4, tr="glide:left", every=3, **k):
        """Shots on the beat. Every third cut (every=) gets a soft transition, the rest are clean cuts.
        shots = [(clip, time), (clip, time, {options})...]; an option beats= overrides the length."""
        for i, s in enumerate(shots):
            o = {**k, **(s[2] if len(s) > 2 else {})}
            o.setdefault("beats", beats if "secs" not in o else None)
            if i and every and i % every == 0:
                o.setdefault("tr", tr)
            self.shot(s[0], s[1], **o)
        return self

    def ride(self, clip, parts, sound=.8, grade=None, tr=None, h=None):
        """One unbroken take with a gliding speed. parts = [(from, to, seconds on screen), ...] that touch each other."""
        r = self.p.clip(clip)
        if parts[-1][1] > r["seconds"] + .05:
            raise VlogError(f"{r['id']} ends at {r['seconds']:.1f}s")
        N, g = [self.p.frames(q[2]) for q in parts], grade or self.grade

        def make(i):
            from . import ramp
            f, n = ramp.take(self.p, r, parts, g)
            return f, sum(n[:i])

        for i, (a, b, s) in enumerate(parts):
            self._add(N[i], dict(clip=r["id"], t=a, talk=False, gain=sound), tr if not i else None, h if not i else None, make=lambda i=i: make(i), label=f"{r['id']} ride")
        return self

    def photos(self, names, secs=None, beats=None, each=None, grade=None, tr=None, h=None, cy=.42):
        """Photos in a row, flipped quickly like stop motion."""
        n, g = self._len(secs or (None if beats else (each or .2) * len(names)), beats), grade or self.grade
        e = each or n / self.p.fps / len(names)
        return self._add(n, None, tr, h, make=lambda: (G.stopmotion(self.p, names, n, e, g, cy), 0), label="photos")

    def prints(self, names, secs=None, beats=None, grade=None, tr=None, h=None):
        """Printed photos on a table."""
        n, g = self._len(secs or (None if beats else 1.6 * len(names)), beats), grade or self.grade
        return self._add(n, None, tr, h, make=lambda: (G.prints(self.p, names, n, g), 0), label="prints")

    def black(self, secs):
        return self._add(self.p.frames(secs), None, None, None, black=True, label="black")

    def _base(self, source, t, look):
        """The exact picture the film shows at this moment, with its look."""
        from .render import frame_of
        if t is None:
            from .look import apply_grade
            from .core import write_frames, read_frames, key
            from PIL import Image
            f = self.p.photo(source)
            out = self.p.cache / f"base_{key(str(f), look, self.p.W, 1)}.mp4"
            if not out.exists():
                apply_grade(self.p, write_frames(out.with_suffix(".raw.mp4"), [G.cover(self.p, f)] * 2, self.p.W, self.p.H, self.p.fr), look.get("grade", self.grade), out)
            return Image.fromarray(next(iter(read_frames(out, self.p.W, self.p.H, 1))))
        return frame_of(self.p, {"clip": self.p.clip(source)["id"], "t": t, "speed": 1.0, "grade": self.grade, **look})

    def title(self, text, source, t=None, secs=None, beats=None, sub=None, y=.38, size=.84, at=(.5, .5), outline=None, depth=True, tr=None, h=None, **look):
        """A chapter title: a big word behind the person in a still from a clip (t given) or a photo (t left out).
        The next shot opens through the letters unless it has its own transition."""
        n = self._len(secs or (None if beats else 2.6), beats)
        return self._add(n, None, tr, h, title=text, label=f"TITLE {text}", make=lambda: (*G.title(self.p, self._base(source, t, look), text, n, sub, y, size, at, outline, depth), 0))

    def meet(self, clip, a, freeze, b, name, line, at=(.5, .5), side="auto", hold=1.6, talk=True, captions=True, outline=None, gain=1.0, **k):
        """Introduce a friend inside a shot that is already playing: it runs from a, stops at `freeze` for `hold` seconds
        while the sound carries on, then moves again from the same picture until b. Never cut away to another clip for this."""
        r = self.p.clip(clip)
        if not a < freeze < b:
            raise VlogError(f"{clock(self.T)}: meet {name}: needs a < freeze < b")
        tr, look = self._split(k)
        F = self.p.frames
        if talk:
            t0, t1, W, warn = speech.quote(self.p, r["id"], a, b)
            if warn:
                self.warnings.append(f"{clock(self.T)} {warn}")
            t1 = max(t1, freeze + hold)
            self._caption(W, t0, t1 - t0, captions)
        else:
            t0, t1 = a, b
        n1, n2, snd = F(freeze - t0), F(hold), lambda t: dict(clip=r["id"], t=t, talk=talk, gain=gain if talk else .5)
        self._clip(r["id"], t0, n1, 1.0, snd(t0), **tr, **look)
        stop = t0 + n1 / self.p.fps
        self._add(n2, snd(stop) if talk else None, None, None, label=f"MEET {name}", meet=name,
                  make=lambda: (G.freeze(self.p, self._base(r["id"], stop, look), name, line, n2, at, side, outline, low=not talk or captions is False), 0))
        n3 = F(t1 - stop - hold) if talk else F(t1 - stop)
        if (t1 - stop - hold if talk else t1 - stop) > .15:
            self._clip(r["id"], stop, n3, 1.0, snd(stop + hold if talk else stop), **look)
        return self

    def meet_group(self, clip, a, freeze, b, people, hold=1.5, **k):
        """Several friends in one frozen picture: the light moves from one to the next.
        people = [(name, line, (x, y)), ...], with an optional "left" or "right" at the end"""
        r = self.p.clip(clip)
        tr, look = self._split(k)
        n, h = self.p.frames(freeze - a), self.p.frames(hold)
        self._clip(r["id"], a, n, 1.0, dict(clip=r["id"], t=a, talk=False, gain=.5), **tr, **look)
        stop = a + n / self.p.fps
        for i, (name, line, at, *side) in enumerate(people):
            self._add(h, None, None, None, label=f"MEET {name}", meet=name,
                      make=lambda i=i, name=name, line=line, at=at, side=side: (G.freeze(self.p, self._base(r["id"], stop, look), name, line, h, at, side[0] if side else ("left" if at[0] < .5 else "right"), None, people[i - 1][2] if i else None, i == 0, i == len(people) - 1, True), 0))
        return self._clip(r["id"], stop, self.p.frames(b - stop), 1.0, dict(clip=r["id"], t=stop, talk=False, gain=.5), **look)

    # ---------------------------------------------------------------- music and sound
    def song(self, name, at=0.0, gain=0.0, duck=6.5, fade=.7):
        """A new song from here; `at` is the second of the song heard at this moment. The old one fades away underneath.
        One song per chapter. Change songs at titles, not for jokes."""
        s = music.songs(self.p).get(name)
        if not s:
            raise VlogError(f"Song '{name}' was not found. Available: {', '.join(music.songs(self.p)) or 'none'}")
        fade = min(fade, self.T)
        if self.cues and self.cues[-1]["t1"] is None:
            self.cues[-1].update(t1=self.T + .7, fo=1.5)
        self.cues.append(dict(song=name, file=s["file"], beat=s["beat"], first=s["first"], len=s["seconds"], t0=self.T - fade, off=at - fade, gain=gain, duck=duck, fi=fade or .02, t1=None, fo=.3))
        return self

    def land(self, at):
        """Slide the running song so that its second `at` (a drop, a chorus) is heard exactly now. Call it right before the big shot."""
        c = self.cues[-1] if self.cues else None
        if not c or c["t1"] is not None:
            raise VlogError("land() needs a song that is playing")
        c["off"] = round(at - (self.T - c["t0"]), 4)
        if c["off"] < 0:
            echo(f"  {c['song']}: the drop comes {-c['off']:.1f}s too early in the song, so it starts late")
        return self

    def end_song(self, fade=2.5):
        if self.cues and self.cues[-1]["t1"] is None:
            self.cues[-1].update(t1=self.T, fo=fade)
        return self

    def sfx(self, name, dt=0.0, gain=0.0):
        """ding, tick, thud, rise, buzz, or your own file in the sfx folder. dt = seconds from now. Few, and each for a reason."""
        self.fx.append(dict(name=name, t=max(0, self.T + dt), gain=gain))
        return self

    def wind(self, secs, dt=0.0, gain=0.0):
        """A soft bed of wind under a quiet outdoor scene."""
        self.fx.append(dict(name="wind", t=max(0, self.T + dt), gain=gain, secs=secs))
        return self

    # ---------------------------------------------------------------- on top of the picture
    def _over(self, make, dt, secs, x, y):
        self.overlays.append(dict(make=make, t=max(0, self.T + dt), n=self.p.frames(secs), x=x, y=y))
        return self

    def place(self, big, small, note=None, secs=3.6, dt=None):
        """Day and place, top left, from here for a few seconds. Right after a title it waits until the letters are gone."""
        if dt is None:
            dt = .6 if self.segs and self.segs[-1].get("title") else .15
        n = self.p.frames(secs)
        return self._over(lambda: (G.tag(self.p, big, small, n, note), 0, 0), dt, secs, .027, .039)

    def count(self, before, after, total, secs=3.2, dt=0.0, failed=False, x=.97, y=.042):
        """Tick off the goal, top right."""
        n = self.p.frames(secs)
        return self._over(lambda: G.counter(self.p, before, after, total, n, failed), dt, secs, x, y)

    def word(self, text, secs=2.4, dt=0.0, size=.5, x=.5, y=.16, color=G.WHITE):
        n = self.p.frames(secs)
        return self._over(lambda: G.word(self.p, text, n, size, tuple(color)), dt, secs, x, y)

    def picture(self, file, secs=3.0, dt=0.0, height=.42, x=.95, y=.12):
        """A cut-out picture (PNG with a see-through background looks best) beside the action."""
        n = self.p.frames(secs)
        return self._over(lambda: G.picture(self.p, file, n, height), dt, secs, x, y)

    # ---------------------------------------------------------------- finish
    def plan(self):
        """What the film looks like on paper, and the mistakes that can be seen without rendering."""
        from .check import plan
        return plan(self)

    def render(self, out=None):
        from .render import render
        return render(self, out)

    def dump(self):
        return json.dumps({"segs": [{k: v for k, v in s.items() if k != "make"} for s in self.segs], "cues": self.cues, "caps": self.caps, "fx": self.fx}, indent=1, default=str)
