---
name: start
description: First steps with the UT99 AI Toolkit for a newcomer. Check Python, packages, helper programs and the UT99 folder, write config.json, draw a first floor plan of a stock map, then pick a module (frag movies, maps, Blender scenes, mods) and suggest prompts. Use when someone opens the toolkit for the first time, asks how to begin or what it can do, or says it does not work yet.
---

# Getting started with the UT99 AI Toolkit

The person may never have used a coding agent, a terminal or Python. Speak plainly, one step at a time, and say
what each command does before you run it. No jargon without a one-line explanation. Keep every reply short.

## 1. Say what this is

In three sentences at most: this toolkit lets an AI agent work with Unreal Tournament 99. It turns recorded demos
into frag movies, draws floor plans of maps, builds new maps from a description, renders scenes in Blender from the
game's own models, and builds small mods. It needs their own copy of UT99 with the OldUnreal 469 patch.

## 2. Check the computer

Run `python tools/start.py` and read its output to the person in plain words.

- `python` not found, or the Microsoft Store opens: Python is missing. Install it for them; they should not have to
  type anything. Say what it is and that it is free, ask once for Python and the packages together, then run
  `winget install -e --id Python.Python.3.12 --source winget --scope user --accept-package-agreements --accept-source-agreements`
  (only for this Windows user, no admin rights; the two last options accept the package's terms, so say that too).
  This session does not see the new PATH yet. Don't make them restart now: use the full path
  `%LOCALAPPDATA%\Programs\Python\Python312\python.exe` wherever a guide says `python`, and say at the end that plain
  `python` works once they reopen the agent. If winget is missing or fails, open https://www.python.org/downloads/ with
  them and have them tick "Add python.exe to PATH" in the installer.
- Missing packages: ask, then run the `python -m pip install ...` line it printed.
- `[found]` UT99 folder: show the path and ask whether it is right. Ask for their nickname as it appears in the kill
  feed (or "skip"), then run the `--game ... --player ...` line.
- `[not found]`: ask where UT99 is installed (the folder with `System`, `Maps` and `Textures`). Never download the
  game, its patch or its music for them, and never search their whole disk.
- `[later]` lines (PowerShell 7, FFmpeg, frag-movie setup) are only needed for some modules. Leave them for step 5.

Run the check again until Python, the packages and the UT99 folder say `[ok]`.

## 3. First result in a minute

Run `python tools/mapatlas/map_atlas.py CTF-Face --paths` (about 20 seconds, reads only). Show
`output/atlas/CTF-Face/CTF-Face_all.png` and explain in one sentence what it shows (floors by height, items, spawns,
flags, the bots' paths). Offer a map they name themselves next.

## 4. Pick a module

Ask what they want to do, in plain words, with one line per choice:

- **Frag movie** from their demos (`/frag-movie`). Needs demos, OBS, FFmpeg and PowerShell 7, and the setup script.
- **A film of bots fighting** on any map, no demos needed (`/bot-film`). Needs FFmpeg 8 or newer and PowerShell 7.
- **A new map** from a description (`/mapgen`).
- **A scene or short film** rendered in Blender from the game's models (`/blender-studio`). Needs Blender.
- **A small mod**, a mutator or game type (`/ut-mod`).
- **More floor plans** or why a map shows black textures (`/map-atlas`).

## 5. Before anything changes the game

Everything except the floor plans changes the UT install (helper packages, maps, INI files). Before the first such
step, say in one line: use a separate copy of UT99, or back up `System` and `Maps` first. Then hand over to the
module's skill, which installs what it needs and asks before every download. For frag movies that starts with
`setup/Setup.ps1` (README, "Install").

## 6. Hand over

Offer three or four prompts they can type next, adapted to their choice:

- "/frag-movie Make a two-minute highlight movie from my best demos, with the game's own music."
- "/bot-film Film bots fighting on DM-Morpheus and cut a one-minute reel."
- "/mapgen Build a small CTF map with a sniper tower in the middle and two lifts to the flag rooms."
- "/blender-studio Render a slow turntable of the Deck16 map as a museum model."
- "/ut-mod Make a mutator that gives everyone low gravity and a shock rifle."

Point them to START-HERE.md for the full list and the README for the details. Finish with one line on what is now
set up and what is still missing.
