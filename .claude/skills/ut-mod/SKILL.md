---
name: ut-mod
description: Build a UT99 mod with the UT99 AI Toolkit - scaffold an UnrealScript package (mutator or game type), write the code, compile it with the game's own ucc, test it from UT's own menus and the log, and pack a player-ready release zip (System/Maps/Help/Screenshots) with a dependency check and a private-data scan. Use when the user wants to make, change, test or release a UT99 mod, mutator, game type or UnrealScript package ("build me a mod").
---

# UT99 mod (UT99 AI Toolkit)

A mod is an UnrealScript package: `ut\<Name>\Classes\*.uc` (plus optional `Models`, `Textures`, `Sounds` to import)
and `ut\<Name>.int`, which puts it into UT's menus. You write the classes, the toolkit compiles them with UT's own
`ucc make` and copies the result back. Read `CLAUDE.md` (rules) first. Working examples in this repo, from small to
large: `ut\DDMind` (a mutator that logs bot decisions), `ut\DDFly` (a console class), `ut\UTSoccer` (a full game type
with its own HUD, bots, camera, `.int` and a plugin mechanism, see `docs/SOCCER.md`). Talk to the user in plain words.

Scripts (all in `tools\`, run with `pwsh -File`):

| Script | Does |
|---|---|
| `New-UTMod.ps1 -Name <Name> -Kind mutator\|gametype [-Title] [-Description] [-MapPrefix]` | scaffold `ut\<Name>\Classes\<Name>.uc` + `ut\<Name>.int` |
| `Build-UTPackage.ps1 -Package <Name> [-Requires <pkgs>] [-Plugins <dirs>]` | copy sources into UT, temp `System\<Name>Make.ini`, `ucc make`, `.u.prev` restored on failure, `.u` back to `ut\`, `.int` into System |
| `Pack-UTRelease.ps1 -Package <Name> -Readme <file> [-Maps <list>] [-Screenshots <files>] [-Extra <files>]` | release zip in `output\release\`, after `release_check.py` |
| `release_check.py <files>` | imported packages per file (warns on non-stock ones), private-term scan of every file, binaries included |

`Build-DD.ps1`, `Build-DDFly.ps1`, `Build-DDMind.ps1`, `Build-UTSoccer.ps1` are thin wrappers around
`Build-UTPackage.ps1` for the toolkit's own packages.

## 0. Prerequisites

- UT99 with the OldUnreal 469 patch and the toolkit's `config.json` (`setup\Setup.ps1`, see `/frag-movie` step 0).
  Nothing else: `ucc.exe` ships with the game.
- **Warn before the first build.** Building writes `.u`/`.int` files into the user's `UT\System` and a temporary
  `<Name>Make.ini`; testing starts the game. Before the first build in a session, tell the user in one line that this
  changes their UT install and recommend a separate copy of UT (or a backup of `System\` and `Maps\`) unless
  `config.json` already points at such a copy. Never overwrite a stock package name.
- **UT must be closed to build.** A running game holds the `.u` files. The build stops a UT the toolkit started and
  refuses one the user started: ask them to close it.

## 1. Brief

Ask what the mod should do, in game terms: what changes for players and bots, when, in which game types. Decide
together:
- **Mutator** (changes an existing game: weapons, gravity, pickups, scoring hooks; can be combined with other
  mutators) or **game type** (own rules, scoring, HUD, map prefix). Prefer a mutator whenever it can do the job.
- A name: letters/digits, no clash with a package in the UT folders (`New-UTMod.ps1` checks). It is the package
  name players see in logs and on servers, so make it distinctive.
- Online play: anything a client must see (HUD, effects) needs replication; say early if the mod is offline-only.

## 2. Scaffold

```
pwsh -File tools\New-UTMod.ps1 -Name LowGravPlus -Kind mutator -Title "Low Gravity Plus" -Description "Moon jumps for everyone."
pwsh -File tools\New-UTMod.ps1 -Name KingOfHill -Kind gametype -Title "King of the Hill" -MapPrefix KOH
```

The `.int` line is what makes the mod appear in Start Practice Session / Host Game:
- mutator: `Object=(Name=Pkg.Class,Class=Class,MetaClass=Engine.Mutator,Description="Title,Help text")`
- game type: `Object=(Name=Pkg.Class,Class=Class,MetaClass=Botpack.TournamentGameInfo)`; the map list then shows the
  maps whose names start with `MapPrefix-` (default property `MapPrefix`, without the dash).
No `.int`, no menu entry: the package still works from a URL (`?Mutator=Pkg.Class`, `?Game=Pkg.Class`).

## 3. Code

- Read the stock class you extend before overriding (export the sources once with
  `ucc batchexport Botpack.u class uc <dir>`; also Engine, UnrealShare). UT99 is UnrealScript 1 (fixed-size arrays only),
  and every overridden function must call `Super.` unless it
  replaces the behaviour on purpose.
- Mutators: keep the chain (`Super.ModifyPlayer(Other)`, `return Super.CheckReplacement(...)`, `NextMutator`).
  `CheckReplacement` / `AlwaysKeep` swap actors, `ModifyPlayer` runs on every (re)spawn, `MutatorTakeDamage` needs
  `Level.Game.RegisterDamageMutator(Self)`, HUD drawing needs `RegisterHUDMutator`.
- Log what happens with `Log("<Name>: ...")`: the log is how you test without watching the screen.
- Config values: `var config` + `Config(<Name>)` on the class gives `System\<Name>.ini`. Never write the user's
  `UnrealTournament.ini` / `User.ini` from a mod.

## 4. Build

```
pwsh -File tools\Build-UTPackage.ps1 -Package LowGravPlus
```

It prints the compiler's Error/Warning lines (`file.uc(line) : Error, ...`); the full log is `System\ucc.log`. Fix
errors in `ut\<Name>\Classes` (never in the UT folder copy: the next build overwrites it) and build again. Warnings
like "unreferenced local variable" are harmless but clean them before a release.

- `-Requires udemo` for a non-stock package yours compiles against (it must already be built in System).
- `-Plugins <dir>`: a package that extends yours (`<dir>\Classes`). **Rebuild plugins after every build of the core
  package**: a plugin compiled against an older core fails to load ("Failed to load ... class not found" or a
  version mismatch). Pass them on every build; the script deletes their old `.u` so a stale one cannot survive.
  Plugins from outside the repo (private packs) stay in the UT System folder only.

## 5. Test from the UT menu

UT owns the screen while it runs: tell the user, and do not use the PC meanwhile.

1. Start UT with `-FORCELOGFLUSH` (the log is written line by line, so it is complete even if UT crashes):
   `System\UnrealTournament.exe -FORCELOGFLUSH`.
2. Game > Start Practice Session: the game type must be in Game Type (with its maps), a mutator under Mutators with
   its title and help text. Start a match with it and play or spectate for a minute.
3. Read `System\UnrealTournament.log`: your own `Log` lines, `Add mutator <Pkg>.<Class>`, `Game class is '...'`, and
   any `Accessed None`, `Failed to load`, `Critical` lines.
4. Quick scripted checks skip the menu: `UnrealTournament.exe DM-Morpheus?Game=Botpack.DeathMatchPlus?Mutator=Pkg.Class -FORCELOGFLUSH`
   or `?Game=Pkg.Class`. **Never add `?Class=` to a test URL**: UT saves it into `User.ini` as the default player
   class, and every later game and demo playback starts with it. If it happened, restore `Class=` in `User.ini`.
5. Quit UT from its menu (Game > Quit). Killing the process makes the next start open the "Recovery Mode" dialog
   (click "Run Unreal Tournament").

Ask the user to play it too and to say what to change; loop back to step 3.

## 6. Package

Write a readme (what it is, how to start it, URL options, requirements, credits, version, how to uninstall), take
two or three screenshots in the game, then:

```
pwsh -File tools\Pack-UTRelease.ps1 -Package LowGravPlus -Readme ut\LowGravPlus\README.txt -Screenshots shot1.png,shot2.png
```

The zip in `output\release\` has the layout UnrealArchive and most mod sites expect (`System\<Name>.u`,
`System\<Name>.int`, `Maps\`, `Help\`, `Screenshots\`). Before zipping, `release_check.py`:
- lists the packages every file imports and **warns on each one that is neither stock UT99 nor in the zip**
  (custom textures or sounds a map uses, `udemo`, another mod): ship it with `-Extra`, or name it in the readme;
- **scans every file, binaries included, for the private terms** of `tools/check_private.py` (your nickname from
  `config.json`, `privateTerms`, user-profile paths, e-mail addresses). A compiled `.u` keeps class names, log
  strings and default properties as plain text, and a map keeps the author field and actor names. A hit stops the
  packing: rename it in the source, rebuild, pack again.

Nothing is uploaded: publishing is the user's call and their account.

## Traps

- UT running during a build: the build fails or keeps the old package. Close UT first.
- `?Class=` in a test URL is saved into `User.ini` (see step 5).
- A plugin not rebuilt after its core: "Failed to load" in the log, the plugin silently missing in the game.
- No `.int` or a wrong `MetaClass`: the package works from a URL but is missing in the menus.
- A game type's `MapPrefix` decides which maps the menu offers; with an unusual prefix the map list is empty until
  maps with that prefix exist.
- Always read the log (`-FORCELOGFLUSH`, `System\UnrealTournament.log`): UnrealScript errors at run time
  (`Accessed None`) never show on screen.
- Edit the sources in `ut\<Name>`, never the copy in the UT folder.
