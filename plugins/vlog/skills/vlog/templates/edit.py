"""The film, in story order. Times are seconds in the source clip. Check with `plan`, then `render --draft`, then `render`."""
from vlogkit import Edit

film = e = Edit(".", grade="cold")        # one look per place: cold, storm, sun, warm, city, night, indoor

# ---- the hook: the best real line of the trip, then the title. Under 15 seconds.
# e.song("first song", at=11.2)
# e.say("CLIP_0001", 75.4, 77.7, grade="storm")
# e.title("THE PLACE", "CLIP_0002", 14.5, beats=4, sub="WHO WENT", at=(.55, .4))

# ---- the goal, so there is a reason to keep watching
# e.shot("CLIP_0003", 5, beats=8, steady=True)
# e.count(0, 0, 5)

# ---- day 1
# e.song("second song", at=12.9)
# e.title("DAY 1", "CLIP_0004", 3.0, beats=4)
# e.place("DAY 1", "THE AIRPORT")
# e.meet("CLIP_0005", 18.1, 20.9, 22.6, "SAM", "Planned the whole trip", at=(.45, .5))
# e.montage([("CLIP_0006", 4), ("CLIP_0007", 12), ("CLIP_0008", 1.5)], beats=4)

# ---- the end: answer the hook, then stop
# e.end_song()
