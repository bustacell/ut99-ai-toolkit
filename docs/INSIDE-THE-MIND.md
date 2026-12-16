# INSIDE THE MIND: filming what UT99 bots are thinking

A film format in development: a real bot match, rendered in-engine from its demo, with an X-ray of each bot's mind
drawn over it. The mind is not invented: a small mutator logs the bots' real decision variables from the running
game (`Botpack.Bot`), the log is aligned with the demo recorded in the same match, and an overlay is projected with
the exact camera of every frame. Status: the technical chain works and three style frames exist (meet the mind,
belief vs reality with an in-engine ghost, a split-view duel with the nerve test); film structure and voice are open.

## 1. What the logger records

`ut/DDMind` (package `DDMind.u`, mutator `DDMind.DDMind`) runs on the server side of an offline bot match and writes
`MIND|<TAG>|t=<Level.TimeSeconds>|...` lines into `System\UnrealTournament.log`:

| Tag | When | Fields |
|---|---|---|
| `S` | every 0.1 s per bot | state (`GetStateName()`), orders + order object, health, location, view rotation, `Destination`, `MoveTarget` (+ location), the actor it faces, enemy, enemy location, `LastSeenPos`/`LastSeenTime`, line of sight, attitude (0 fear, 1 hate, 2 ignore, 3 friendly), `RelativeStrength`, weapon + weapon state |
| `BOT` | first sight of a bot, and again whenever skill/aggressiveness change | team, skill, aggressiveness, combat style, accuracy, strafing, camping rate, jumpy, favourite weapon, class; name LAST |
| `STATE` / `ENEMY` / `ORDERS` | on change (polled every tick) | from, to |
| `VOICE` | the bot's repeat-filter message changed | voice message type + id. The number is an index into the speaking bot's own voice pack (`otherstring(n)` of its `VoicePack` class); the same index means different lines in different packs, so read the pack's source before naming a line |
| `GOAL` | `GoalString` changed | Epic's own debug text ("Ambush ... path there", "attract check", "Nothing cool, so camp") |
| `COMBO` | the bot's shock rifle entered `ComboMove` | enemy, skill (attempt odds in `ShockRifle.uc`: `FRand() < 0.3 + 0.35 * skill`) |
| `KILL` | `ScoreKill` | killer, victim (used for the alignment) |
| `DMG` | every hit on a player (`MutatorTakeDamage`) | attacker, victim, damage after the game's scaling, damage type, victim health before the hit, hit height `h` (0 = feet, 1 = top of the collision cylinder). A sniper headshot is type `Decapitated`, a sniper body hit `shot`, shock beam and combo blast `jolted` |
| `BOOM` | a shock combo really detonated (an `ut_ComboRing` appeared) | instigator, location. `COMBO` is only the attempt; many attempts never detonate |

Ids are PlayerIDs (`p<n>`), the same ids the demo scan uses in `POS`/`DEATH`/`PID` lines.

## 2. Workflow

```powershell
.\tools\Build-DDMind.ps1                                   # UT must be closed
.\tools\mapgen\Playtest-Map.ps1 -Map CTF-Coret -Bots 6 -Seconds 130 -Mutator 'DDMind.DDMind' -Record
#   -Mutator replaces the default InstaGib: standard weapons + the logger. Use 'Botpack.InstaGibDM,DDMind.DDMind' for both.
#   For combo-heavy telemetry (COMBO lines) stack 'Botpack.ShockArena,DDMind.DDMind': shock combos come up without waiting for
#   shock rifle pickups, so a short match yields many more COMBO events.
#   Copy the MIND lines out of System\UnrealTournament.log right away (the next UT start overwrites it).
.\tools\Scan-Demo.ps1 -Demo <recordings\mapgen\<map>-bots.dem>   # then MOVE the scan files out of output\scans
python tools\mind\mind_align.py mind.log <demo>.rich.log mind.json
python tools\mind\mind_hits.py mind.log --align mind.json --json hits.json   # real headshots and combos, demo seconds
python tools\mind\mind_clean.py shots.json cams\     # clipping gate: a clean camera for every shot, or NOT CLEAN
```

**Footage checks.** Three tools keep bad footage out of a cut before anyone reviews it:
- `mind_hits.py` lists what the game really did: headshots that took the head off (type `Decapitated`), sniper body
  hits, and every detonated combo with the players its blast hit and killed. A kill-feed scan can't tell these apart
  from near misses, and a `COMBO` line is only an attempt. Pick moments from this list, not from the kill feed.
- `mind_clean.py` runs `mind_director.py` on every shot with a list of camera variants (styles at several distances,
  heights and lenses, plus the presets `vclose`, `highclose`, `tele`, `high`) and keeps the first one with no
  clearance fail and the subject in frame from 0.8 s before to 0.5 s after the key moment. A shot no variant can film
  cleanly is reported NOT CLEAN: re-cut it instead of shooting it. Clean does not mean big: look at one still per shot
  (a long-lens camera from far away passes with a tiny player).
- `tools/jump_check.py FILM.mp4 --cuts plan.json` runs over the finished cut and fails on a jump: a step in the
  picture's own motion (a zoom that snaps back, a re-render that starts late) or a planned cut between two versions of
  the same picture. Flashes and light changes are listed but don't fail.

Named bots and the whole chain (style-frame stage):

```powershell
.\tools\mind\Run-MindMatch.ps1 -Map CTF-Face -Named Loque,Xan -Bots 6 -Seconds 300 -Difficulty 6 -Name face-4v4
.\tools\mind\Run-MindMatch.ps1 -Map 'DM-Deck16][' -Game DM -Named Loque,Xan -Seconds 180 -Name deck-duel
#   -> recordings\mind\<name>.dem + <name>.mind.log; scan, move the scan files, align as above
python tools\mind\mind_moments.py deck-duel.mind.json --top 6     # meet / belief / fear / duel candidates
.\tools\mind\Grab-MindFrame.ps1 -Demo <dem> -T 36.2 -Cam 'mode=static p=x,y,z at=x,y,z fov=90 lag=0' `
    -Ghost 'id=2 p=x,y,z yaw=233 glow=1.6 shell=UnrealShare.Belt_fx.ShieldBelt.N_Shield' -Out <dir>\B
python tools\mind\mind_style.py B.json     # {"kind": "meet|belief|duel", "mind", "shots": [{png, pose, bot}], "ghost"}
```

- `addbotnamed <Name>` adds a bot by its roster name (`[Botpack.ChallengeBotInfo]` in User.ini). Xan is not in the
  roster: put him into a spare slot (back up User.ini first): `BotNames[n]=Xan`, `BotClasses[n]=Botpack.TBossBot`,
  `BotSkins[n]=boss`, `VoiceType[n]=Botpack.VoiceBoss`, `CombatStyle[n]=0.5`, `BotJumpy[n]=1` (the ladder's own values,
  `RatedMatchChal4.uc`), `BotSkills[n]=1` to make him one step stronger than the rest.
- **Belief ghosts in-engine:** `ddghost id=<PlayerID> p=x,y,z yaw=<deg>` spawns a frozen copy of that player's model at
  the remembered spot (`DDGhost.uc`); `shell=<texture>` draws it as a glowing shell like UT's shield belt
  (`UnrealShare.Belt_fx.ShieldBelt.N_Shield` = gold). A plain translucent copy is invisible in shade. The ghost is real
  geometry, so walls hide it: choose the camera so it is in view.
- **Exact anchors:** with `pose=1` every POSE line also carries `pawns=id:x,y,z:yaw;...`, the players' positions in
  that very frame. Anchor labels to these, not to the mind log (log samples are 0.1 s apart and the alignment has
  ~0.1 s error: up to ~80 uu off).
- **Camera spots:** pick candidates and test them in the game with `ddtrace from=<spot> to=<target>` for every target
  (bot, enemy, ghost; `hit=None` or a hit within ~70 uu of the target = visible); keep spots that see all of them. A
  hand-picked spot or a spot between two targets is often inside a crate or behind a ramp. `ddcam mode=static` pulls
  the camera from `at` toward `p` until the first wall: give `at` a point in open space on the view line.
- **Stills without "PAUSED":** `Grab-MindFrame.ps1` crawls the demo to T at 0.25x and then runs it at 0.01x instead of
  pausing.
- **Style:** one family (Bahnschrift: Bold Condensed state word, Light tracked caps), hairline elbow leaders, footprint
  dots for the next seconds of travel, a dashed gold thread from the bot to its remembered enemy, a soft dark halo
  under all overlay pixels instead of plates. Duels: split view with the game's nerve test as a scale: the enemy's
  `RelativeStrength` against `Aggressiveness + 0.2 - Skill * 0.06` (`DeathMatchPlus.AssessBotAttitude`; above it =
  fear).

Moving sequences (motion stage):

```powershell
.\tools\mind\Shoot-MindSequence.ps1 -Demo <dem> -From 31.0 -To 38.4 -Fps 120 -Cam '<ddcam args> rt=0' `
    -Ghost 'id=2 p=x,y,z yaw=233 from=31.75 until=36.4 slot=0 shell=...; id=1 p=... slot=1 shell=...' -Out <dir>\belief
.\tools\Render-Clip.ps1 -Demo <dem> -Start 31.0 -End 38.4 -Camera cam -Cam '<same ddcam args>' -HideHud -Output audio-belief.mp4
python tools\mind\mind_film.py sample.json        # segments: kind, dirs, bots, from/to, speed, ghosts, audio, chapter
```

- **`ddshoot fps=120 from= to=`** (any ddcam mode) saves one screenshot every 1/fps DEMO second while the demo crawls
  at 0.04x and logs `DD|FRAME|t=..|n=..|loc|rot|fov|pawns=..` for it: overlays match every frame exactly, whatever the
  game's frame rate. 120 fps per demo second = smooth 60 fps at half speed. ~25 real seconds per demo second.
- Ghosts get `from=` / `until=` demo times (fade 0.25 s): the belief disappears the moment the bot sees the real
  enemy again (`los` turns true in the log).
- Follow cameras: use `rt=0` (smoothing on the demo clock, as in a normal-speed render); they need ~1-2 s to find
  their target after a respawn or a seek, so start the capture earlier than the moment.
- Sound: the same span recorded in real time with Render-Clip (same camera, so the listener is in the same place);
  `mind_sound.py` fits it to the picture (see "Game sound" below).
- A camera that passes the clearance check can still frame badly (bots tiny behind big foreground geometry): look at
  a contact sheet of every capture before using it. Where a good capture clips a wall for a moment, jump-cut across
  that window (picture and sound together) rather than dissolving: a dissolve doubles the bots and their labels.
- Overlay animation: the shown state word types on over 0.35 s when the decision changes; FallingState and TakeHit
  do not replace it (jumps and hits are not decisions); no label for a bot outside the frame; `labelTop` keeps state
  words under the duel's nerve scale; beliefs hang below the ghosts, decisions stand above the bots.

Planned cameras: `python tools\mind\mind_director.py shot.json out\shot` plans a camera path against the map's real
BSP (`ut_map.py` geo JSON) and the pawn positions (a capture's frames.txt, else the mind log). Every 0.2 s it scores
candidate spots around the subject: hard rules (wall clearance, line of sight to head and body, not above the
subject, at most 38 degrees down, subject inside the frame), soft costs (the other bot hidden, too close to the lens
or out of frame, view cone blocked, style direction, distance). A Viterbi pass picks the smoothest path; segments that
swing through walls are banned and re-planned. Beat styles: `follow` (behind the direction of travel), `two` (subject
and other in one frame; `swing=200` gives a reverse shot behind the other), `side`; `frame=0.3` lets the subject sit
off centre. Output: `.ddpath.txt` (send before the shot), `.cam` (the `ddcam mode=path` args), `.check.json`. A
two-shot only exists while the bots see each other; when that window is short, cut to a separate reverse shot.
cam_check's `inside` flag is a false positive under open sky; clearance and line of sight are what count.
- `static_best`: one still camera for the whole beat, for 3D overlays that must not move. It is fitted over every key
  that uses it (the pre-roll too, when it is the first beat): every anchor in frame with a clear line to its head and
  body at every sampled moment. When nothing fits it backs off and widens the lens, says so, and renders with that lens.
- `point: [x, y, z]` on any beat is a third anchor (a belief ghost, a hitbox to show): a clear line to it is a rule,
  framing it is a cost (`point_frame`, default 0.75 of the half fov). The camera aims partly at it (`point_mix`, default
  0.3 of the way from the players' focus) and backs off until it fits with the players: aiming between the players
  alone let a fixed point drift out of frame while they ran away from it. The last ~0.3 s of a beat already glides
  towards the next beat's subject; if the point must stay to the very end, start the next beat that much later.
- Framing the other player is a cost too. `two`/`side` back off on their own when the pair is too far apart for the
  lens (up to `max_dist`, default 4x `dist`), but a pair that still does not fit is dropped from the picture without an
  error. **Read `out_of_frame` in `.check.json` (also printed) before shooting:** it lists every span where an anchor
  the beat asks for leaves the frame. The clearance report alone said "0 fails" for a two-shot that lost one player
  for 1.7 s in the game.
- Shoot a planned path with `Shoot-MindSequence.ps1 -Cam "<.cam contents>" -Timeline <.ddpath.txt>`: the time column
  sends the keys at the right demo time. `Render-Path.ps1` is for paused static scenes and sends lines as they are.

Game sound: `tools\mind\mind_sound.py` uses every source sound at most once (an earlier version cut a grain at every
onset and the grains overlapped: each shot was heard several times, a stutter). Real speed (>= 0.85x) resamples;
0.5-0.85x is a pitch-preserving rubberband stretch; deeper slow motion plays only the strongest events, each once at
normal speed at its film time, cut before the next source event, with a dark reverb bloom, over a quiet low-passed
stretch of the span; freezes (and creeping shots under 0.06x) ring out as a spectral freeze of the instant; rewinds
are tape-style (reversed, band-limited). Sources are peak-normalised first (OBS captures can sit near -40 dBFS). The
module also has a small synthesized kit (whoosh, sub_hit, riser, reverb) and BS.1770 metering (lufs, true_peak).

Film mix: `tools\mind\film_mix.py PLAN.json OUT.wav` mixes all parts of a film once: every narration line through one
dry chain (high-pass, de-esser, gentle compression, EQ; no echo) to the same loudness, music cues normalised per cue,
game stems per part, designed effects; ducking is an envelope computed from where the voice speaks (ramps down before
the first word, no compressor pumping); one linear gain to the target loudness and a true-peak lookahead limiter.
Let music change only between chapters (in the black gaps), never mid-scene; mixing per chapter and normalising
again on the whole film makes levels jump and pump.

Rendering: `ddcam ... pose=1` logs `DD|POSE|t=..|loc=x,y,z|rot=pitch,yaw,roll|fov=..|frame=..` for every applied
view. `python tools\mind\mind_overlay.py mind.json frame.png out.png --t <demo s> --bot <id> --pose "<POSE fields>"`
draws one bot's state, route, last-seen ghost and the real enemy over a frame.

World overlays, `tools\mind\mind_ar.py`, drawn through the same camera pose (`cam_for(pose, w, h)`):
`draw_hitbox` is the bot's collision cylinder (radius 17, half-height 39, from the bot classes' defaults) with the
headshot slice above 0.62 of the half-height (the sniper rifle's rule; the shock rifle has none); `draw_shock_sphere`
is a blast at its real radius (70 for a ball, 250 for a combo). Composite with `tools\mind\mind_glow.py`
(`halo_composite(frame, overlay_rgba, vig=vignette(h, w))`): halo, vignette and alpha blend in 8-bit OpenCV, a few
times faster per 1080p frame than float NumPy and within 3 levels of it. Code plates: `tools\mind\code_card.py
SOURCE.uc --start N --lines 18 --hl 7,8 --title ... --out card.png` (a clip: `render_clip()`); render only the toolkit's own `.uc`
files, never the game's source. Pick the overlay frames by distance: a bot 300 uu away gives a readable cylinder, one
at 50 uu fills the frame.

## 3. Traps found

- **Two clocks.** The log uses `Level.TimeSeconds`, which runs at game speed; stock bot matches use Hardcore mode
  (1.1x). The demo scan uses real demo seconds, and the demo starts after the match did. `mind_align.py` fits
  `demo_t = scale * log_t + offset` on the deaths both sides saw (scale comes out ~0.909 = 1/1.1); the remaining error
  is the scan's own DEATH sampling (~0.15 s). Deaths before `demorec` exist only in the log: pairs are matched from
  the end per victim.
- **Personality is set after the bot spawns.** The first `BOT` line shows defaults (skill 1, aggressiveness 0.2);
  the logger writes `BOT` again when the values change. Use the last `BOT` line per bot.
- **UT99's Pawn has no `FocalPoint`** (that is Unreal 2+). Gaze = `ViewRotation` and the `FaceTarget` actor.
- **UnrealScript does not allow bool arrays** ("Bool arrays are not allowed"): use byte.
- **`RelativeStrength`/`AttitudeTo` are not pure:** they call `Weapon.RateSelf`, which can draw random numbers. The
  logged match is the recorded one, so this is harmless, but an observed match is not the same as an unobserved one.
- **The mutator is not in the demo** (hidden, `RemoteRole=ROLE_None`; the package name does not appear in the .dem):
  the demo plays without `DDMind.u`.
- **`ddcam mode=static` with `at=` traces from `at` toward `p`** and stops at the first wall, so a hand-picked spot
  can end up inside geometry (black frame). Safe camera spots: points from the bots' own tracks (e.g. where the
  filmed bot will be 1.5 s later, +20-80 uu) looking back at it.
- **Paused screenshots show uDemo's "PAUSED" text** even with `ddhud 0`; style frames from a paused demo need it
  hidden or painted out, real renders run unpaused.
- **`?Difficulty=` in the URL does not set bot skill.** Bots take `Difficulty` from the roster in User.ini
  (`ChallengeBotInfo`, 0-3 novice, 4-7 = skill 0-3). `set Botpack.ChallengeBotInfo Difficulty 6` before `addbots`
  applies it for the session (Run-MindMatch and Playtest-Map do this now; older Playtest-Map runs used whatever
  User.ini held).
- **`?` belongs to PowerShell variable names:** `"...?Game=$gameClass?GoalTeamScore=0"` reads the variable
  `$gameClass?GoalTeamScore`, the game type silently falls back to deathmatch. Use `${gameClass}`.
- **The first `BOT` line has no team yet** (255): the logger re-logs on team, skill and aggressiveness changes.
  Aggressiveness changes during play for some bots (Xan: re-logged often).
- **Behind-the-bot cameras rarely show the enemy** of a retreating or hunting bot (it is behind the camera). Belief
  vs reality needs a reverse angle or a high view that holds the bot, the last-seen spot and the real enemy.
- **The narrator must never talk over himself.** Hand-placed line times drift as soon as a line is re-voiced or a
  chapter re-timed. `film_mix.mix()` now runs `check_narration` first: every line's spoken end (trailing silence
  ignored) must be at least `min_gap` (default 0.5 s) before the next line starts, across part borders too; the mix
  refuses to run otherwise.
- **Sync words to pictures by measurement, not by ear.** For each sentence that names an event ("fifty-three", "he
  turns"), take the word's time from the line's pause segments (phrases split at punctuation map 1:1 to segments
  when the counts match; otherwise interpolate by characters) and the event's film time by inverting the shot
  anchors. Engine-drawn tags flip ~0.02 demo s after the timeline time: in near-frozen slow motion (0.02x) that is
  a whole second, so anchor on the flip as seen in the frames, not on the timeline line.
- **The subject of a kill shot is usually the victim.** The camera has to be where the hit lands. Check the PlayerID
  against `mind_hits.py`: a swapped id gives a perfectly clean shot of the wrong player.
- **A combo's blast damage is logged before its `BOOM`.** The blast hurts the players in `Explode`, and the ring
  shows up in the next tick, so the `DMG` lines of a combo come up to one tick before the `BOOM` line.
  `mind_hits.py` matches `jolted` hits by the same player up to 0.15 s before it. One detonation can show the ring
  twice in the same tick; the reader drops the copy.
- **Near-freezes step.** Below ~0.05x the demo's ~120 states per second become a few distinct images per second
  (each crossfaded); keep them short or let them fall on a held, thinking moment.
