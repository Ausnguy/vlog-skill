# Footage

## Take stock
```
VLOG init trip --name "Lisbon" --footage D:/DCIM E:/phone
cd trip
VLOG inventory         # every clip: size, frame rate, HDR, 360
VLOG sheets            # .vlog/sheets/clips_*.jpg, look at all of them
VLOG photos            # photos too: the best title pictures are often here
VLOG transcribe        # word by word; the longest step, run it in the background
VLOG read CLIP         # a transcript with times; '?' marks words it was not sure of
VLOG find "are we lost"
VLOG stills CLIP@14.5 CLIP@16 OTHER@3   # exact moments, before they go into the edit
```
Point `footage` in `vlog.json` at the real folders; nothing is copied or changed. A clip is called by its file name
without the ending, or any part of it that is unique.

**Clocks lie.** Cameras are often set to the wrong day. Put clips in order by what they show, not by their date.

**Names.** Speech recognition gets names wrong. Ask for the list once and put it in `"corrections": {"Micah": "Mika"}`.
To learn who is who, compare clothes, glasses and hair across clips. If you are not certain, ask; a wrong name on
somebody's face is the worst mistake in a film for friends.

**Hidden problems.** Look for a finger on the lens, a strap, a street number, a card or a screen with private details,
and people who did not agree to be filmed.

## Making weak footage usable
- **Shaky scenery:** `shot(..., steady=True)`, also with `speed=.6` for real slow motion. Use it for two to four seconds.
- **Dark:** `lift=1.3` to `1.8` with `grade="night"`. Beyond that it turns to mush; choose another shot.
- **HDR phone clips** are converted by themselves. If skin looks grey, ffmpeg has no `zscale` (see `doctor`).
- **Upright phone video** plays over a soft copy of itself. `fit="cover"` crops it to fill the frame instead.
- **Bad picture, great line:** `cover()` the voice with other shots from the same place.

## 360 footage
```
VLOG look360 CLIP 14        # eight directions at that second
e.shot("CLIP", 14, secs=3, view=(170, -5, 92))                       # yaw, pitch, field of view
e.shot("CLIP", 14, secs=4, view=[(0, 170, -5, 95), (1, 140, -3, 84)])  # a slow move between two views
```
- Yaw is left and right, pitch is up (positive) and down, field of view 80 to 100 looks like a normal camera.
- The view stays on its subject while the camera turns. Move less than 40 degrees in a shot.
- Never show a face at the seam between the lenses (near yaw +90 and -90) close to the camera.
- It reads `.insv` files with both lenses inside (Insta360 X series). Older two-file recordings must first be exported by
  the camera's own free app.
