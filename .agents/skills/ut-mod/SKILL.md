---
name: ut-mod
description: Build a UT99 mod with the UT99 AI Toolkit - scaffold an UnrealScript package (mutator or game type), write the code, compile it with the game's own ucc, test it from UT's own menus and the log, and pack a player-ready release zip (System/Maps/Help/Screenshots) with a dependency check and a private-data scan. Use when the user wants to make, change, test or release a UT99 mod, mutator, game type or UnrealScript package ("build me a mod").
---

# UT99 mod (Codex entry point)

The workflow is maintained once for every agent, in `.claude/skills/ut-mod/SKILL.md` at the repository root.
**Read that file completely now and follow it step by step.** Everything in it applies to you; where it says
"Claude", read "you", and where it names a slash command such as `/ut-mod`, it means this skill.

Before you start, read `AGENTS.md` and `CLAUDE.md` (the project rules). Ask the user before every download and before
changing anything outside the toolkit folder and the game folders, exactly as the workflow says.
