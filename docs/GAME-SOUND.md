# The game's own sound in a film

What viewers know best about UT99 is how it sounds. Three things go wrong most: a bot call that is cut off in the middle,
the wrong announcer, and a recording with other programs in it.

## Record it cleanly

`Film-Map.ps1 -Sound` and `stage.py --sound` let the game write its sound into a file itself. OldUnreal's 469 patch plays
through OpenAL Soft, which can do that instead of using the speakers. So muted speakers don't matter, no other program gets
into the take, and nobody hears anything while it records. Without that patch, or with `-Speakers`, the recorder takes what
the default output device plays: turned down or muted speakers then give a quiet or silent take.

For your own launcher: start the game with the environment variables `ALSOFT_DRIVERS=wave` and `ALSOFT_CONF=<file>`; the
file says

```
[general]
drivers = wave
channels = stereo
sample-type = float32
[wave]
file = C:/takes/take.al.wav
```

- **Use `float32`.** A big fight goes to more than twice full scale; 16 bit would clip it for good. `tools/mapgen/al_sound.py`
  turns it down and writes a normal WAV. The take is then quiet on average: raise it with a limiter when you cut the film.
- **The file's creation time is about 50 ms early** as the start of the sound. `al_sound.py` adds that. When you lay sound and
  picture together yourself, check it on a muzzle flash.

## Use the original announcer

Many installs have a modded `Announcer.uax`; `docs/HEADSHOT.md` section 8.3 says how to tell and where the user's own
original can come from. Never replace the game's file. For one take:

```powershell
.\tools\mapgen\Film-Map.ps1 -Map "DM-Deck16][" -Sound -Announcer C:\sounds1999\Announcer.uax
```

The game takes a package from the first folder in its `Paths=` list that has it, so the recorder puts that folder first in its
own copy of the ini. The announcer talks mostly to the player who made the kill: a film of bots alone has little of it, a
scene with a real player has a lot.

**Check the finished film**, not the plan. Export both packs (`ucc batchexport`) and compare:

```
python tools\sound_match.py FILM.mp4 C:\sounds\announcer_1999 C:\sounds\announcer_installed
```

A voice that is in the film gives dozens of hits; the other one gives none.

If a film already has the wrong voice, record it again. Subtracting the wrong voice from the mix works only partly (about
15 to 20 dB in a test, less under gunfire).

## Bot calls and shouts

- **Never lay a random piece of a recorded match under another picture.** Bots talk all the time, and the piece starts and
  ends in the middle of a call. `sound_match.py` lists every call in a recording with its time and says when the end of a
  voice is missing.
- For a scene that is not played live, build the sound from single samples of the game, one per event you see: the shot, the
  steps, the flag, the hit. Then nothing is cut and everything fits the picture.
- A full taunt works where the narrator is silent and somebody in the picture could have said it. Two or three in a film are
  enough.
- Don't set every sample to the same loudness. Short, quiet ones (steps, a brass shell) then get huge peaks; keep
  them 10 to 20 dB under the shots.
