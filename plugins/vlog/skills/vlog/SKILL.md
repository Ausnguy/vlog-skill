---
name: vlog
description: Turns a folder of trip or day footage (GoPro, phone, 360, photos) into a finished YouTube vlog with a story, friend introductions, captions, real songs, smooth transitions, an honest review loop, and a matching title and thumbnail. Covers indexing and transcribing footage, planning, editing in code, colour, 360 reframing, sound mixing, automated checks and strict reviewer agents. Use when the user asks to edit a vlog, make a video from trip footage, cut GoPro or Insta360 clips, make a travel or hiking edit, fix a vlog's pacing, music, intro or transitions, or make a thumbnail for one, or types /vlog. For product, launch or promo videos use a launch-video skill instead.
license: MIT
compatibility: Python 3.10+, ffmpeg with libass, numpy, scipy, opencv, pillow. Optional - faster-whisper (captions), rembg (people cut-outs), pillow-heif (iPhone photos), an NVIDIA card (faster). Windows, macOS and Linux.
---

# Vlog

Make a vlog that people watch to the end, from footage that nobody planned. The project behind this skill needed eleven
versions of one film. Almost every revision came from the same few mistakes: clips without a story, effects without a
reason, too many songs, and showing work that nobody had looked at closely. This skill front-loads those lessons.

**Read [taste](references/taste.md) before you plan anything.** It holds decisions the owner already made, so they are
never asked for twice. If it conflicts with another file here, taste.md wins.

`VLOG` below means `python <this skill's folder>/scripts/vlog.py`. Run it with `-h` for every command.

## What "done" means
1. **The film:** 1440p or the footage's best size, steady frame rate, -14 LUFS, every caption checked.
2. **A phone copy** under 30 MB, because that is where the user will watch it.
3. **A title and thumbnail** that look like the film's own opening. The user picks from options.
4. **Evidence:** `VLOG check` finds nothing, strict reviewers have scored it, and you say plainly what is still weak.

## Rules that are never traded away
- **Look before you claim.** Never describe a frame you have not opened. After every render, pull frames from each part
  you changed. A passing check is not a look.
- **You cannot hear.** Measure sound, say it was measured, and ask the user to listen to the two or three places that
  matter most.
- **Real events only.** Captions say what was said. If a word is unclear, cut the line or leave it out. Never guess a
  name, invent a number, or put a real person somewhere they were not. No generated footage of real people.
- **Whole sentences.** Never cut someone off. `say` keeps whole words and warns when a line goes on.
- **The user's files are read only.** Work beside the footage, never in it. Keep every version the user has seen, so
  "the last one was better" can be answered by going back.
- **Ask before** installing, paying, uploading, publishing, or changing anything on an account. A pasted key is used for
  the session and never written to a file. See [publishing](references/publishing.md).

## The loop

**0. Preflight.** `VLOG doctor`. It installs nothing; show the user the commands it prints and ask.

**1. Take stock.** `VLOG init trip --footage <folders>`, then `inventory`, `sheets`, `photos`, `transcribe`.
Look at every sheet. Read every transcript with real talk in it. Write down the ten best lines, the ten best pictures,
who is who, and what the trip was trying to do. Ask the user only what the footage cannot tell you: names and spellings,
songs, anything that must stay out. One message, not a form. → [footage](references/footage.md)

**2. Find the story.** One sentence: *who* tried to do *what*, and *what happened instead*. Everything serves it or goes.
Build hook, goal, chapters, turning point, payoff, ending. → [story](references/story.md)

**3. Choose the songs.** One per chapter. `VLOG songs` shows tempo, energy and drop-outs. → [music](references/music.md)

**4. Write `edit.py`** in story order. Pick exact moments with `VLOG stills CLIP@SECONDS ...` first; do not trust memory
of a contact sheet. → [editing](references/editing.md)

**5. `VLOG plan`** and fix what it lists. It is free and catches cut-off lines, song drop-outs, tags over faces, captions
on top of each other, and shots too short to read.

**6. `VLOG render --draft`**, look at frames from every scene, fix, then `VLOG render`. Full renders reuse every shot
that did not change.

**7. Review.** `VLOG review`, then hand `brief-*.md` to fresh, strict reviewers. Fix what they find, render, and repeat
with *new* reviewers until the score stops moving. Never tell a reviewer the score you want. → [review](references/review.md)

**8. Deliver.** `VLOG phone`, send it, and write a short note: what changed, the honest score and what limits it, and what
to listen for. Then thumbnails, then publishing, each on the user's word. → [thumbnails](references/thumbnails.md)

## When the user gives feedback
- **Find the exact moment first.** Pull frames of the version they liked and the version they did not, side by side,
  before changing anything. "It was better before" nearly always has one concrete cause.
- **Fix the cause everywhere,** not only where they pointed. If one intro feels random, check them all.
- **Keep what they praised.** Write it down, and check it is still there in the next version.
- **A general remark is a rule.** Add it to taste.md in one line, so it is never needed again.
- **For looks (titles, thumbnails), show options before changing anything public.** Make them truly different, not four
  versions of one idea.

| They say | It usually means | Do |
|---|---|---|
| "boring" | no goal, or shots without a reason | rebuild around the one-sentence story; cut a fifth |
| "choppy" | cuts to unrelated clips, cards that interrupt | grow the moment out of a running shot; longer shots |
| "makes me sick", "bouncy" | zoom kicks, shake, overshoot | remove all of it; clean cuts and glides |
| "random" | an effect or text with no cause in the picture | tie it to a line or an object, or delete it |
| "music cuts in and out" | too many songs, stops for jokes, or the song itself drops out | one song per chapter, crossfades, check `songs` |
| "AI slop" | templates, narration, stock effects, over-explaining | take things out; let people talk |
| "doesn't match" | the thumbnail or title promises another video | build it from the film's own opening |
| "sucks" | the idea is wrong, not the polish | do not polish; bring different ideas |

## Working with helpers
Give reviewers and researchers a written brief and a folder of their own, and let them only read. Two agents never write
the same file. Check their claims against the pixels before acting on them.
