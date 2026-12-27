# UT99 AI Toolkit: instructions for coding agents (Codex and others)

This file is the entry point for agents that read `AGENTS.md` (OpenAI Codex and others). The project rules are
maintained in one place for every agent: **read [CLAUDE.md](CLAUDE.md) first and follow it.** Everything in it applies
to you, not only to Claude Code: where it says "Claude", read "you".

The most important rules, in short (CLAUDE.md has the full list and the reasons):
- Never modify the user's demo files, and back up game and OBS config files before changing them.
- The tools need a real Windows desktop: UT and OBS own the screen while scanning or rendering. Run long jobs in
  the background and tell the user what they will see.
- Use `-LiteralPath` for any path derived from a demo name (names contain `[` and `]`), and parse-check edited
  PowerShell scripts.
- Never print the OBS WebSocket password (`runtime\obs-websocket.json`).
- Never commit game assets, renders or personal data (players' names, demo file names, stats). Enable the privacy
  hook once per clone: `git config core.hooksPath .githooks`. Never bypass it.
- Nothing is published or uploaded unless the user asks.

Workflows (skills):
- **Getting started (first run, setup check, first result, which module):** `.agents/skills/start/SKILL.md` points
  to `.claude/skills/start/SKILL.md`; it runs `python tools/start.py`.
- **Frag movie from demos:** `.agents/skills/frag-movie/SKILL.md` (Codex) points to the shared workflow in
  `.claude/skills/frag-movie/SKILL.md`, so both agents follow the same steps.
- **Blender studio (scenes, shorts and map showcases from UT's own assets):** `.agents/skills/blender-studio/SKILL.md`
  points to `.claude/skills/blender-studio/SKILL.md` (built on `docs/BLENDER.md`).
- **Map generation (maps from code, builds, screenshots, bot playtests):** `.agents/skills/mapgen/SKILL.md` points to
  `.claude/skills/mapgen/SKILL.md` (built on `docs/MAPGEN.md`).
- **UT99 mods (mutators, game types: scaffold, build with ucc, test from the menu, release zip):**
  `.agents/skills/ut-mod/SKILL.md` points to `.claude/skills/ut-mod/SKILL.md`.
- **Reading existing maps (floor plans per level, items, bot paths; missing or conflicting packages):**
  `.agents/skills/map-atlas/SKILL.md` points to `.claude/skills/map-atlas/SKILL.md` (built on `docs/MAPATLAS.md`).
- **Bot film (a bot match on any map, filmed and cut to a reel; no demo, no OBS):** `.agents/skills/bot-film/SKILL.md`
  points to `.claude/skills/bot-film/SKILL.md`.
- **Staged scenes in the real game (placed figures, planned camera, a sky that stops):** `docs/STAGE.md`.
- Everything else (the other film formats) is in the README sections and `docs/`; start with `docs/HANDOVER.md` for
  the game side.

Checks you can run without the game: `python -m unittest discover -s tests -v`, `pwsh -File tests/Test-PowerShell.ps1`
and `python tools/check_private.py --all` (in a Git checkout). Before a long scan or render, run the read-only
preflight `tools\Test-Toolkit.ps1 [-Plan <plan.json>]` and fix every FAIL first.
