# UT99 AI Toolkit

An AI toolkit for Unreal Tournament 99 with three modules: the Demo Director (the user's demos -> cinematic,
music-synced frag movies), the Blender studio (scenes rendered from UT's own assets) and map generation (maps from
code, `docs/MAPGEN.md`). A newcomer's first run is `/start` (`.claude/skills/start/`, runs `tools/start.py`: setup
check, first floor plan, module choice). Each module is a skill: the Demo Director workflow is `/frag-movie`
(`.claude/skills/frag-movie/SKILL.md`), the Blender studio is `/blender-studio` (`.claude/skills/blender-studio/`)
map generation is `/mapgen` (`.claude/skills/mapgen/`) and UT99 mods (UnrealScript mutators and game types: scaffold,
`tools/Build-UTPackage.ps1`, menu test, release zip) are `/ut-mod` (`.claude/skills/ut-mod/`). Reading existing maps (top-down floor plans per level
with items, spawns and bot paths; why a map shows black textures) is `/map-atlas` (`.claude/skills/map-atlas/`, built on `docs/MAPATLAS.md`; tools in `tools/mapatlas/`). Filming a bot match on any map, without a demo or OBS, is `/bot-film` (`.claude/skills/bot-film/`; game package `ut/DDFilm`, recorder `tools/mapgen/Film-Map.ps1`, picker `film_pick.py`). Staged scenes in the real game (placed figures that turn on cue, a planned camera with cuts, a sky that stops) are `tools/mapgen/stage.py` with the game package `ut/DDStage`: `docs/STAGE.md`. `docs/HANDOVER.md` has the architecture and ~30 traps already solved; check it
before debugging. Settings (nickname, UT folder, demo folders, OBS, portable tool folders) are in `config.json`,
which `setup/Setup.ps1` creates. Scripted scenes rendered in Blender from UT's own assets (skits, taunt movies,
demo moments with free cameras) are in `tools/blender/`; read `docs/BLENDER.md` first. Headless Linux notes,
including the Literal Voice Pack skits, are in `docs/LINUX.md`, `docs/LINUX-FINDINGS.md` (Vol. 1), `docs/LVPS-VOL2-FINDINGS.md` (Vol. 2), `docs/LVPS-VOL3-FINDINGS.md` (Vol. 3) and `docs/LVPS-VOL4-FINDINGS.md` (Vol. 4; Windows resume is `docs/LVPS-VOL4-WINDOWS.md`). The UT99 Bot Yearbook (portraits, pages and a music-synced showcase) is in `docs/BOT-YEARBOOK-FINDINGS.md`. YouTube Shorts from that yearbook are in `docs/BOT-YEARBOOK-SHORTS.md`. Bullet time in-engine (speed
ramps, freezes at 0.02x with a real-time camera, the "slomo 0" film with its UI layer and sound design) is in
`docs/BULLETTIME.md`. ONE TAKE films (a whole highlight as one continuous camera move: `ddtake` rig timelines,
whip-pan respawns, skill-based footage choice, normal-weapon games) are in `docs/ONETAKE.md`. HEAD SHOT films
(sniper headshots in bullet time: a DDBullet flies to the head, optional Ultra Gore effects through the separate
`DDUltraGore.u`, heads burst and stay gone, original announcer) are in `docs/HEADSHOT.md`. Making-of films (a 4K
documentary about one `/frag-movie` run for an audience that doesn't know the game, with narration, Blender arena
shots from the scan data, a vertical Short and staged thumbnails) are in `docs/MAKINGOF.md`. Read its section 6
before showing a draft: explain every term, show style frames before long renders, no invented facts. Hologram
showcase films (several maps rebuilt as Blender holograms from their map files, one combo replayed in each, a flash of
the real footage after it) are in `docs/HOLOGRAM.md`. Its section 3 is the on-screen type standard: no chip plates,
no filler sentences or trivia counts; real title design. Check real footage for other players' names and chat.
THE CLEANER (a silent animated short: a rigged UT player model pushing a cart, mopping, fitting a panel, ending on
the user's real combo at that spot) is in `docs/THE-CLEANER.md`. Read its sections 3-4 before animating any UT
character that holds or touches something: UT arms reach only ~0.40 m from shoulders that sit behind the body, so
measure every grip (`PALM-MISS`), let props follow the real palm, and gate long renders behind reviewed animatics.
INSIDE THE MIND (a bot match with the bots' real decision variables logged by the `DDMind` mutator, aligned with
the demo and projected over in-engine frames with the exact camera pose) is in `docs/INSIDE-THE-MIND.md`.
UTSoccer (an 11 v 11 bot football game type with a broadcast HUD, and SOC-* stadium maps sharing one pitch layout)
is in `docs/SOCCER.md`. Never launch it with `?Class=` (UT saves that class as the default player in User.ini).
Films without Blender, a graphics card or the running game, for example in a cloud session (UT Studio, `ut_studio.py`, renders
figures, maps and small scenes in software OpenGL and makes their sound, subtitles and titles; sharper skins, music
from weapons, optical illusions, long renders in pieces) are in `docs/CLOUD-FILMS.md`. Recording the game's own sound cleanly, the original
announcer and finding which game sounds play in a recording: `docs/GAME-SOUND.md`. Run its checks on every finished
film: `tools/flash_check.py` (photosensitive viewers), `tools/av_sync.py`, `tools/film_gaps.py` (holes) and `tools/frame_check.py` (one-picture faults). UT Studio doesn't replace Blender:
showpieces that live from their light, map tours and crowds stay there. Choose with the table at the top of
`.claude/skills/blender-studio/SKILL.md`.
X-ray (`tools/xray/`, `docs/XRAY.md`) draws a whole map from outside with its own textures and baked light, in seconds per
still: explainer films about how a map is built, cutaways, far-away rooms. No players, decoration or bounced light.
MINIATURES (stock maps as museum models, one camera through the whole gallery without a cut) is in
`docs/MINIATURES.md`. Read its section 2 before any camera flight over or through map geometry: the user rejects
every clipped, brushed or dissolving wall, so keep the camera above the geometry around it with a margin, check the
view (not just the camera point) and check every frame before a long render.

Footage taste (learned the hard way): pick windows by skill, not kill count. Objective play (flag carry, defense,
captures) plus skill kills with few or no own deaths beats a high kill count in a crowded game (spawn kills, trading
deaths). Say how often the player dies in a proposed window. Gore is a per-film choice; ask. Don't show the user
being killed unless they ask after seeing it (a headshot on the author was cut after review).
A scan counts kills; it can't tell whether the most memorable seconds are spent on missed shots. Before any Blender or
edit work, watch each finalist once at game speed with HUD and sound and write down the moment you remember. In
reviews ask "Which moment would you replay?", not "Does this look good?" (a yes to the second can hide the wrong clip).

Hard rules:
- Never modify, move or delete the user's demo files or demo folders. Treat them as read-only.
- Back up any config file before changing it (Setup.ps1 does this into `backups\`).
- The toolkit changes the UT install it points at (packages, maps, INI files). On a user's first setup or first mod
  build, recommend a separate copy of UT (or a backup of `System\` and `Maps\`) in one line; never touch stock packages.
- Ask before every download. Use only the official sources in `docs/PORTABLE.md`. Never download the game or its
  music from anywhere; they come from the user's own copy.
- Portable install: keep everything inside the portable folder. Don't install anything system-wide, don't write
  to `%APPDATA%` or the registry, and don't change PATH permanently (the tools add `binDirs` per process).
- Edit scripts with the Edit tool, not bulk regex replaces. Parse-check PowerShell after editing
  (`[System.Management.Automation.Language.Parser]::ParseFile`).
- Use `-LiteralPath` for any path derived from a demo name (names contain `[` `]`).
- UT must be closed to rebuild `DemoDirector.u` (`ucc.exe make ini=DDMake.ini`, no dash).
- Long jobs (scan/render) run in the background; the game owns the screen meanwhile. Tell the user what they'll see.
- Never print the OBS WebSocket password (`runtime\obs-websocket.json`, OBS `plugin_config\obs-websocket\config.json`).
- Nothing gets published or uploaded unless the user asks.
- Never commit extracted game assets (`assets/`), rendered frames or videos. They are © Epic Games, and the repo ships only
  the extraction code.
- Never commit personal data: the user's nickname or other players' names, their stats or counts, demo file names,
  personal folders, drive or machine names, todo lists, film verdicts. That belongs in the user's private data
  folder (see README "Keeping your data outside the checkout"); docs here describe methods and use "YourNick".
  The pre-commit hook (`git config core.hooksPath .githooks`, runs `tools/check_private.py`) blocks the user's
  private terms; never bypass it with `--no-verify`. Run `python tools/check_private.py --all` before a release.
- Changes are welcome as pull requests. If you downloaded the ZIP instead of cloning, `check_private.py --all` needs a
  Git checkout; `python tools/check_private.py --dir <folder>` checks any folder.

