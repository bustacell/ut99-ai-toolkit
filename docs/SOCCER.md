# UTSoccer: 11 v 11 bot football inside UT99

`UTSoccer.u` is a game type that runs an 11 v 11 football match between bots, filmed like a TV broadcast: a
pre-match flyover with starting line-ups, a scorebug and radar, slow-motion goal replays, set pieces (throw-ins,
corners, goal kicks, free kicks, penalties, offside), cards, a penalty shootout and a full-time stats card. Every
player carries a Shock Rifle, so the UT side of it is never far away: beams and combos knock the ball around, scorers
get hunted by the opposing keeper, powerups drop onto the pitch and fallen players respawn after a delay.

The two sides are fictional and use the four UT team colours: `RED` (Thunder Crash), `BLU` (Iron Guard), `GRN`
(Slime Runners) and `GLD` (Golden Deck). Squads are drawn at random from 28 stock UT characters (soldiers,
commandos, Skaarj hybrids, the cows, Xan), so any of them can end up in goal.

## Run it

Build the package once (UT closed):

```powershell
powershell -ExecutionPolicy Bypass -File tools\Build-UTSoccer.ps1
```

Build the Deck 16 stadium (needs the extracted textures from `python tools\blender\extract_assets.py`):

```powershell
python tools\soccer\gen_deck16_stadium.py
powershell -ExecutionPolicy Bypass -File tools\mapgen\Build-Map.ps1 -T3D runtime\deck16_stadium\SOC-Deck16Stadium.t3d -Map SOC-Deck16Stadium -TexturePackages UTtech2,UTtech3,DecayedS,HubEffects -CustomTextures runtime\deck16_stadium\textures
```

Watch a match:

```powershell
& "<UT>\System\UnrealTournament.exe" "SOC-Deck16Stadium?Game=UTSoccer.SoccerGame?HalfSeconds=120?Penalties=1"
```

The build also copies `ut\UTSoccer.int` into `System`, so "UTSoccer (Bot Football)" shows up under Start Practice
Session / Host Game with every `SOC-` map; a menu match uses the defaults below. A release zip for players holds
`System\UTSoccer.u`, `System\UTSoccer.int`, the `Maps\SOC-*.unr` files and a readme: the maps and the package need
only stock UT packages. `tools\Pack-UTRelease.ps1 -Package UTSoccer -Maps <SOC maps> -Readme <file>` builds that
zip and checks it (see `/ut-mod`).

Do not add `?Class=` to that URL: UT saves it as your default player class in `User.ini`, and normal play and demo
playback then start as the soccer camera. The game spawns its broadcast camera without it.

URL options:

| Option | Meaning |
|---|---|
| `HalfSeconds=15..900` | real seconds per half (the clock always shows 90 minutes) |
| `Home=` / `Away=` | `RED`, `BLU`, `GRN` or `GLD` (default RED vs BLU; two sides never share a colour) |
| `Penalties=1` | a draw goes to a penalty shootout (`TestShootout=1` forces one) |
| `Gore=0` | players still fall, but no blood, pools or gibs |
| `Intro=0`, `Replays=0` | skip the flyover / the goal replays |
| `Lineup=0`, `LineupSeconds=20` | skip / time the starting line-ups walk-past after the flyover |
| `WaitGo=1` | hold the flyover on its first frame until the console command `socgo` (25 s at most); the recording script uses it so the video starts with the whole flyover |
| `ClubPack=Package.Class` | load an optional club pack (see below) |
| `Drama=0` | no live slow motion, goal-line shot camera or final-minutes tension (see below) |
| `Announcer=Package` | add football calls from an optional sound package (see below) |
| `Taunts=0` | bots stay quiet (default: they shout their own UT taunts after frags, goals and in quiet play) |
| `HomeSquad=` / `AwaySquad=` | fixed squad: a UT ladder preset (`STEEL`, `LEGION`, `IRONGUARD`, `BLACKLEGION`, `RAWSTEEL`, `THUNDERCRASH`, `BLOODREAVERS`, `DARKPHALANX`, `VENOM`, `REDCLAW`, `IRONSKULL`) or a comma list of bot names, first name in goal. Open slots are filled at random from all 75 UT characters; without the option the whole squad is random. Presets also set the team name |
| `SimSpeed=1..8` | run the simulation faster in lock-step (no intro or replays) |
| `Seed=N` | repeatable match |

In the match: Fire cycles the cameras (TV broadcast, wide, spidercam, behind goal, free), AltFire returns to the TV
director, `togglehud` hides the HUD, and `soccam X Y Z LookX LookY LookZ [FOV]` holds a fixed camera for screenshots
(`soccam off` ends it).

Scripts in `tools\soccer\`: `Playtest-Soccer.ps1` (one match, screenshots and the `UTSOCCER|` telemetry from the
log; `-NoGore`, `-Penalties`, `-Record`), `Calibrate-Soccer.ps1` (many fast matches for score statistics),
`Record-Soccer.ps1` (records one live match with OBS, flyover to full time), `Shoot-Soccer.ps1` (screenshots of a soccer map from a JSON camera list in a live match; demo playback of these maps
is not reliable for that).

## Broadcast director

The TV camera cuts to close-ups at kick-offs, throw-ins, goal kicks, free kicks and offsides (the player taking
it), and now and then follows the player on the ball in midfield for 2-3 s. Replays pick the angle by goal type:
headers side-on at goal-mouth height, long-range goals ride behind the ball, the rest alternate between the net
cam and the low corner cam. Close-up cameras stay over the pitch (|X| <= 1760, |Y| <= 1120), because some stadiums
put their advertising boards right at the touchline. Kill streaks get UT's announcer (double/multi/ultra/monster
kill in a 3 s window, then killing spree to godlike), one call at a time.

## Club packs

Clubs beyond the four built-in sides come from a club pack, loaded with `?ClubPack=Package.Class`. The simplest one
is built in: `?ClubPack=UTSoccer.SoccerIniClubs` reads `System\UTSoccerClubs.ini` (format in the header of
`SoccerIniClubs.uc`): clubs with HUD colours and the UT team skin they wear, squads (shirt number and name per
formation slot), venues (the fixture and subtitle a map plays when the URL names no clubs) and rivalries (a derby
name for a pairing), plus whether gibs are off by default. Adding clubs or a new stadium fixture needs no compiling.
For more, subclass `SoccerClubPack` in your own package and build it with
`tools\Build-UTSoccer.ps1 -Plugins <folder>\<Package>` (rebuild it after every UTSoccer.u build; UT refuses a pack
compiled against an older UTSoccer.u and logs `WARN|clubpack not loaded`). Keep files with real clubs or people
outside this repo.

## Drama (live slow motion)

In real-time matches (`SimSpeed=1`) a shot struck within ~1350 uu of goal cuts to a low camera behind that net and
runs at 0.42x speed for ~0.75 s (then eases back; at most once every 9 s), a goal runs at 0.3x for ~1.1 s and the
final whistle at 0.45x. In the last 12 % of a close second half (one goal or less between the sides) a "FINAL
MINUTES" banner appears and the TV camera frames tighter. The live cameras drift slightly, like a camera operator.
`?Drama=0` switches all of this off.

## Announcer packs

The stock UT announcer lines (first blood, headshot, killing spree...) always play. `?Announcer=Package` adds football
calls from a sound package of your own, looked up by name: `Goal`, `Header`, `Penalty`, `Shootout`, `SuddenDeath`,
`Saved`, `WhatASave`, `OwnGoal`, `RedCard`, `KickOff`, `FinalMinutes`, `HatTrick`, `HalfTime`, `FullTime`,
`ManOfTheMatch`, `Klassiker` (said on the flyover when the match subtitle contains it), `RedScores`, `BlueScores`,
`RedWins`, `BlueWins`, `OffThePost`. Missing names are skipped. The football call comes first and the UT call follows
it; lines are queued so they never talk over each other. Build such a package like a club pack: a folder with
`Sounds\*.wav` and one class holding `#exec AUDIO IMPORT FILE="SOUNDS\Goal.wav" NAME="Goal"` lines (no GROUP), passed
to `Build-UTSoccer.ps1 -Plugins`. Do not name the option `?Voice=`: UT treats that as the player's voice and saves
it into User.ini.

## Stadium generator

`tools\soccer\gen_football_stadium.py <preset.json> [work_dir]` builds an open-air floodlit stadium around the
standard pitch: painted, mown grass, two-tier side stands with an LED ring, a two-tier end or a steep single-tier
terrace per end, filled corners with an optional away block, roofs with a floodlight fascia, optional steel pylons,
LED boards, a banner and a night sky. The crowd is painted into the tier textures in the preset's colours. A preset
is a small JSON file (`tools\soccer\stadium_presets\shock_stadium.json` is the fictional example); keep presets of
real venues outside this repo. Build with `tools\mapgen\Build-Map.ps1 -T3D <work>\<MAP>.t3d -Map <MAP>
-TexturePackages UTtech2 -CustomTextures <work>\textures` and check it with `Shoot-Soccer.ps1 -Shots
<work>\<MAP>.shots.json`.

## Maps: the pitch contract

Every `SOC-*` map uses the same pitch, so the game, the formations and the cameras work on all of them: floor
`Z = 0`, `X` in [-1800, 1800], `Y` in [-1150, 1150], goals at `X = +-1800`, `Y` in [-210, 210], `Z` in [0, 155].
Bots stay inside |X| <= 1890, |Y| <= 1220, so keep that floor clear. The cameras need open air up to |X| = 2140 at
goal height and up to Y = 1860, Z = 980 on the near side.

`SOC-PitchArena` is a plain open-air stadium. `SOC-Deck16Stadium` is the pitch inside a hall built from DM-Deck16][.

## How the Deck 16 stadium was matched to the stock map

A hall full of Deck16 textures does not look like Deck16 by itself (the first version used the right textures and
read as a generic green warehouse). What made the difference, measured from the stock map's polygons and lights in
`assets/ut/maps/DM-Deck16][.json`:

- **Textures in their stock roles.** Count which texture the stock map puts on floors, walls and ceilings and copy
  that: `rClfFlr9x` floors, `rClfWl5x` lower wall band under `rClfTrm3` trim, `rClfWl2` panels, `rClfWl3` upper
  walls, `rClfClg2` ceiling with `rClfLit2x` light strips, `rClfWl7` vent columns, `rClfBox2` / `rClfBoxX` crates,
  `dSlimeBs` around the slime and `HubEffects.Goop3` as the slime. The stock `rclfwl4-RED` / `-BLU` walls give each
  goal end its team colour.
- **The pitch is the Deck16 floor.** The generator tiles the real `rClfFlr9x` image (from your install) at its
  native 1 uu per texel and paints the lines on top, in six 1024 px tiles of 1300 uu. A procedural "metal" floor never
  looked right.
- **Deck16 shapes.** Inward-leaning upper walls, sloping catwalk bridges, slime channels with the green glow coming
  from below, stepped side decks with trim edges, crate stacks.
- **Deck16 lighting.** The stock map has ~230 lights, most near-white with radius 8 to 16 (200 to 400 uu), plus green
  over the slime and a few amber and teal accents. A few huge lights (radius 160 = 4000 uu) flatten everything; use
  pools of light over the pitch (radius ~50) and many small ones elsewhere. `Goop3` must stay lit (not `PF_UNLIT`):
  unlit it renders pale cyan, lit by the green slime lights it is Deck16 green.

Compare against the original with reference shots from one of your own Deck16 demos
(`tools\mapgen\Shoot-Map.ps1 -FromDemo <demo> -Map <label> -Shots <json>`) before changing the look.

## Telemetry

Each event goes to the UT log as `UTSOCCER|EVENT|key=value|...|t=<seconds>|min=<match minute>`: `START`, `TEAMS`,
`KICKOFF`, `SHOT`, `SAVE`, `GOAL`, `CORNER`, `GOALKICK`, `FRAG`, `FRAG_REVENGE`, `RESPAWN`, `REBALANCE`, `PICKUP`,
`REPLAY_START`, `HALFTIME`, `SHOOTOUT_KICK`, `MOTM`, `FULLTIME` and more. Films can cut on these timestamps.
