# Music

Use real songs the user likes. Ask for a folder or a few names; do not fill a film with stock loops. Say once that famous
songs may be claimed on YouTube (see [publishing](publishing.md)); free music is at the Free Music Archive, Pixabay and
the YouTube Audio Library.

## Choose
```
VLOG songs --need 90
```
It prints tempo, an energy picture, and the steadiest stretch. What to look for:
- **Drop-outs.** Many modern songs cut to silence every few bars. Alone it is a style; under talk it sounds as if the edit
  is broken. Pick another stretch, use `fill-gaps SONG FROM TO` for a short hole, or choose another song.
- **Room for voices.** Busy vocals fight with talk. Keep them for montages.
- **Fit.** Let the song disagree a little: calm music under chaos, heavy music under a slow walk.

"Loose beat" means the tempo may be wrong. If cuts feel late, set it: `"tempo": {"song name": 112}`.

## Use
- One song per chapter, changed at a title. `song()` crossfades by itself.
- `at=` is the second of the song that is heard at that moment. Start at a bar with energy, not at the intro.
- `beats=` cuts exactly on the beat. Four beats is a normal montage shot.
- Big moment coming? Start the song, lay the shots, then call `land(112.0)` right before the big shot. The whole song
  slides so that its drop lands there. Nothing restarts.
- Leave one quiet place in the film, at the turning point: `end_song()`, `wind()`, voices. It makes the next song count.

## What the mixer does for you
Voices are levelled to the same loudness. The song steps back under talk, stays back through short pauses, and makes room
in the range of the voice. Quiet passages of a song are lifted, so it never disappears. Places melt into each other;
voices are cut tight. The whole film is set to -14 LUFS with one fixed gain, because automatic loudness pumps.

You cannot hear any of this. `VLOG check` measures it: holes, places where the music nearly vanishes, peaks. Then ask
the user to listen to the song changes, the drop, and the quietest talk.
