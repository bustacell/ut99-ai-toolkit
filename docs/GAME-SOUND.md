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

**An empty map can be truly silent.** The game only plays what lies close to the camera, and some maps have nothing there
(DM-Tempest and DOM-Olden have no ambient loops at all). When another map records with sound, the recorder is fine: lay a
loop of the map or of the game under the picture (`tools/blender/ut_export.py` gets it out of the package), and keep it
quiet.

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

## The original announcer in a film from a demo

A demo only plays with exactly the packages it was recorded with, so the 1999 `Announcer.uax` is refused ("version mismatch")
when the demo was recorded with another one. Silence the wrong voice instead, and lay the original on in the edit:

1. **Find out which package speaks.** It is not always `Announcer.uax`: many servers bring their own sound pack, and muting
   only the announcer then changes nothing. After the demo has started, the `USES GUID=... PKG=...` lines in
   `System\UnrealTournament.log` name every package it uses. Export the candidates (`ucc batchexport`; packs from a server
   are in `Cache\` as `<GUID>.uxx`: copy one out under its real name from `cache.ini` first) and run `sound_match.py` on a
   normal take.
2. **Record with those packages silenced:**

   ```powershell
   .\tools\Render-Clip.ps1 -Demo <demo> -Start 2:01 -End 2:11 -Player YourNick -MuteSounds Announcer,ServerPack
   ```

   `mute_sounds.py` makes copies with the same package ID and silence in place of the sounds; the game finds them first
   through its own copy of the ini. Your UT sound files and your own ini are only read. Everything in the package goes silent, so
   check that it holds no shots or hits you need. `-MuteSounds` always starts the game anew, also with `-Reuse`.
3. **Lay the original calls on the kills.** Take the times from the scan log, not by ear. In real time the call came about
   0.33 s after the logged kill in our demos; measure it on one call of the normal take. In slow motion place the call by
   the kill you see on screen, never before it, and let it ring out over the next cut.
4. **Check the finished film** with `sound_match.py` against the server's pack (no hits) and the original (your calls). Some
   samples are the same in both packs; a hit on one of those proves nothing.

A second recording of the same moment starts a few hundredths of a second earlier or later. Before you put its sound under
the picture of the first one, measure the shift on the shots.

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
