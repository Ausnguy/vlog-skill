# Editing in code

`edit.py` builds the film from top to bottom. Every call adds to the end. All times are seconds in the source clip.

```python
from vlogkit import Edit
film = e = Edit(".", grade="cold")

e.song("opener", at=11.2)
e.say("GX0101", 75.4, 77.7)                               # first and last word; whole words are kept
e.title("LISBON", "GX0102", 14.5, beats=4, sub="FOUR PEOPLE, ONE KEY", at=(.55, .4))
e.count(0, 0, 5)
e.song("day one", at=12.9)
e.title("DAY 1", "IMG_2231", beats=4)                     # a photo: no time
e.place("DAY 1", "THE WRONG STATION")
e.meet("GX0103", 18.1, 20.9, 23.5, "MIA", "Has the tickets", at=(.45, .5))
```

## People
| Call | What it does |
|---|---|
| `say(clip, a, b)` | Someone talks. `captions=[(t0, t1, "text")]` to correct them, `False` for none. |
| `cover(clip, a, b, [(clip2, t), (clip3, t)])` | The voice over other pictures. |
| `meet(clip, a, freeze, b, name, line, at=(x, y))` | Introduce a friend inside a running shot. `talk=False` when nobody speaks. |
| `meet_group(clip, a, freeze, b, [(name, line, (x, y)), ...])` | One frozen picture; the light moves from friend to friend. |

`at` is a point on the person, 0 to 1 from the top left. Choose a `freeze` moment with a clear face and open eyes. If the
wrong person lights up, give `outline=[(x, y), ...]` around the right one.

## Pictures
| Call | What it does |
|---|---|
| `shot(clip, t, secs=)` or `beats=` | One shot. `speed=.5` slow, `speed=6` fast, `sound=0` mute. |
| `montage([(clip, t), ...], beats=4)` | Shots on the beat; every third cut glides. |
| `ride(clip, [(a, b, secs), ...])` | One take with a gliding speed, for rides, walks and drives. |
| `photos([...], each=.2)` / `prints([...])` | Stop motion / photos on a table. |
| `title(text, clip, t)` | A word behind the person. The next shot opens through its letters. |
| `black(secs)` | Black, for one punchline or the end. |

**Look options** on every clip: `grade`, `zoom=1.3`, `at=(x, y)` for what the zoom keeps, `lift=1.4` for dark shots,
`steady=True`, `view=` for 360, `fit="cover"` for upright video.
**Transitions:** `tr="glide:left"`, `glide:up`, `dive` (forward, for travel), `melt` (snow and sky go first),
`dissolve` (time passes), `letters` (after a title, by itself). `h=` is its half length in frames.

**Grades:** `cold`, `storm`, `sun`, `warm`, `city`, `night`, `indoor`, `none`. One per place, kept for the whole scene.

## Sound and tags
`song`, `land`, `end_song`, `sfx("ding", dt=-1)`, `wind(5, dt=-5)`. Tags go over what was just added or comes next:
`place("DAY 2", "THE TRAIL", "9,480 FT")`, `count(1, 2, 5)`, `word("NOPE", dt=-1.5)`, `picture("map.png", secs=3)`.
`dt` is seconds from the end of the film so far, so `dt=-2` means two seconds ago.

## Work in small steps
1. Write one chapter. `VLOG plan`. `VLOG render --draft`. Look at frames. Only then write the next.
2. `VLOG frames "out/Trip draft.mp4" 1:04 1:06.5 1:09` shows exact moments of the film.
3. For a joint that feels wrong, look at eight frames across it; `VLOG review` makes these strips for every transition.
4. Before a bigger change, copy `edit.py` and the last good film to `versions/`.

## Traps this kit already avoids, if you do not work around it
- Two shots joined from separate encodes drift and stutter. Here one pass writes every frame.
- Cutting to a card for a name feels random. `meet` cannot do it.
- A zoom made of whole pixels crawls. Moves here are sub-pixel.
- A freeze taken from the source looks different from the graded film. `meet` and `title` freeze the graded picture.
- Text behind a person can hide the word. `title` puts it in front when more than 45% would be hidden, and says so.
