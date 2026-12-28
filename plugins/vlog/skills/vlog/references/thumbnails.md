# Title and thumbnail

They are one idea in two halves. The picture and the title should not say the same thing.

## What works for friend and travel vlogs
From looking at 85 real thumbnails of this kind next to their views (a pattern, not proof):
- **One real picture, one idea.** Three to eight friends close together, or one person in the place.
- **No text, or one to four words.** Often small, lowercase, white, with a full stop.
- **Short, plain titles,** mostly under 45 characters. The title is the situation; the picture is the feeling or the joke.
- Weak ones share collages, clip art, arrows, outlined red and yellow letters, and long titles with "|" lists.
- A giant place name reads as a travel guide. Use it only when it is the film's own title screen.

## Match the film
Whatever wins the click must be what plays. Build it from the opening: its shots, its colour, its lettering, its black
bars if it has them. Put the thumbnail beside the first ten seconds. If they look like two different videos, start again.

## Make options
```python
# thumbs.py, next to edit.py. Run it with: VLOG run thumbs.py
from vlogkit import thumbs
from edit import film as e

thumbs.title_card(e, "GX0102", 14.5, "LISBON", "1.jpg", at=(.55, .4), letterbox=True, grade="storm")
thumbs.still(e, "GX0110", 97.3, "Oh no, Sam!", "2.jpg", grade="storm")       # a paused frame with a real line
thumbs.words(e, "IMG_0042", None, "never again.", "3.jpg", xy=(.94, .2))         # a group photo and a few words
thumbs.mock(e.p, [("1.jpg", "Forty Hours"), ("2.jpg", "the edit")], [("real1.jpg", "a real video's title")], "mock.jpg")
```
1. Go through `VLOG photos` first. The best thumbnail is often a photo nobody thought about.
2. Make three or four that differ in *idea*: the fall, the group, the place, the face.
3. Look at the mock page and at the phone-size row. If you cannot tell what it is at 168 pixels, it does not work.
4. **Show the options with a title each and let the user pick.** Change nothing public before that.
5. If they dislike all of them, the idea was wrong. Research real examples or ask which past thumbnail they liked, then
   bring different ideas instead of polished versions of the same one.

Titles: write twenty, keep four of different kinds: a bare fact ("Forty Hours"), the attempt ("we tried to cross
lisbon on foot"), a real line from the film, the mood. Read them aloud. If nobody would say it, drop it. Every fact must be true.
