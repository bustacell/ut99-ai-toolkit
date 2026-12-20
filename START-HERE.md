# Start here

New to AI coding agents? This page takes you from nothing to your first UT99 floor plan in about 15 minutes, and
then to frag movies, maps, Blender scenes or mods. You type what you want in plain English; the agent runs the tools.

## What you need

- A Windows 10 or 11 PC with **your own copy of Unreal Tournament (1999)** and the free
  [OldUnreal 469 patch](https://github.com/OldUnreal/UnrealTournamentPatches/releases).
- An AI coding agent: **Claude Code** (needs a paid Claude plan or an API account) or **Codex** (OpenAI). The
  steps below use Claude Code; Codex works the same way.

> [!WARNING]
> Everything except the floor plans changes your UT install (helper packages, maps, settings). Use a separate copy of
> UT for the toolkit, or back up its `System` and `Maps` folders first.

## 1. Get the toolkit

Download the ZIP from the [latest release](../../releases/latest) and unzip it to a short path without spaces, for
example `C:\UTToolkit`.

## 2. Install Claude Code

Get the Claude desktop app and use its **Code** tab, or install the command-line version: open **PowerShell**
(press Start, type `powershell`, press Enter) and run:

```powershell
irm https://claude.ai/install.ps1 | iex
```

Sign in when it asks. The [Claude Code page](https://claude.com/claude-code) has the details.

## 3. Open the toolkit and type /start

In the desktop app, pick the toolkit folder as the project. On the command line:

```powershell
cd C:\UTToolkit
claude
```

Then type:

```
/start
```

The agent checks your PC, installs Python and its packages if they are missing, finds your UT folder (or asks you for it) and draws a floor plan of
CTF-Face with its items, flags and bot paths. Then it asks what you want to make. It asks before it installs or
downloads anything. In Codex, type `$start` instead.

## 4. Pick what to make

Some prompts to copy:

- `/frag-movie Make a two-minute highlight movie from my best demos, with the game's own music.`
- `/mapgen Build a small CTF map with a sniper tower in the middle and two lifts to the flag rooms.`
- `/blender-studio Render a slow turntable of the Deck16 map as a museum model.`
- `/ut-mod Make a mutator that gives everyone low gravity and a shock rifle.`
- `/map-atlas Draw floor plans of all my CTF maps and tell me which ones have the longest flag runs.`
- `/bot-film Film bots fighting on DM-Morpheus and cut a one-minute highlight reel.`
- `Something went wrong. Read the last error and fix it.`

No demos? `/bot-film` films a match between bots. Frag movies need recorded demos (`.dem` files), OBS Studio and FFmpeg. The agent installs those with you on the
first `/frag-movie` run. While it records, UT plays on screen: do not use the PC until it is done.

## Without an agent

Every step also runs by hand. Install Python first (`winget install Python.Python.3.12` in PowerShell, then open a new
PowerShell window). `python tools/start.py` checks your setup and prints the next commands. The
[README](README.md) lists them all.

## When something goes wrong

| Problem | Fix |
| --- | --- |
| `python` opens the Microsoft Store or is "not recognized" | Type `/start`: the agent installs Python for you. Just installed? Close and reopen the agent or PowerShell once. |
| "does not look like a UT99 folder" | Give the folder that contains `System`, `Maps` and `Textures`, not `System` itself. |
| A demo fails with "missing packages" | It was recorded on a server with custom maps or mods you do not have. The agent lists them. |
| The game looks different after the toolkit ran | Setup backs up your settings to `backups\`. Ask the agent to restore them. |
| The agent did something you did not want | Say so. It is your PC: ask it to undo, or to explain first and wait. |

## Words you will see

- **Agent**: an AI that can read files and run commands on your PC, with your permission.
- **Skill**: a written recipe the agent follows, started with `/name` (`/start`, `/frag-movie`, `/mapgen`, `/map-atlas`, `/bot-film`, ...).
- **Demo**: a recording of a match (`.dem`) that UT can play back. The frag movies are filmed from them.
- **config.json**: your local settings (UT folder, nickname, demo folders). It stays on your PC.
