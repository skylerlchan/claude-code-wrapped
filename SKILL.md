---
name: claude-code-wrapped
description: Spotify Wrapped for Claude Code. Reads the user's local Claude Code history and builds a funny year-in-review page plus a share card sized for X. Use when the user says "wrapped", "/wrapped", "claude code wrapped", "my year in claude code", "year in review", or asks how much they used Claude Code this year.
---

# Claude Code Wrapped

Builds the user's year in Claude Code from files already on their machine. Nothing is uploaded.

## Run it

```bash
python3 ~/.claude/skills/claude-code-wrapped/scripts/wrapped.py
```

If the skill lives somewhere else, run `scripts/wrapped.py` from this skill's folder.

Options: `--year 2026`, `--out <dir>` (default `~/claude-wrapped`), `--no-open`, `--demo` (made-up numbers), `--json` (raw stats).

The script takes up to a minute. Most of that is a grep through old transcripts.

## What it makes

- `wrapped-<year>.html`: the full page, styled like a Claude Code session. It opens in the browser.
- `card-<year>.png`: a 1200x675 share card. It needs Chrome or Chromium. Without one, the script leaves `card-<year>.html` to screenshot.
- A ready-to-post tweet, printed at the end.

## After it runs

1. Tell the user their three best numbers in one short paragraph: tokens, API-price estimate, top typo or personality.
2. Show the tweet text.
3. Give the card's path so they can attach it.

Never post to X or anywhere else for the user. The page has a "Post on X" button that they press themselves.

## Where the numbers come from

- `~/.claude/stats-cache.json`: sessions, messages, tool calls, streaks, models, tokens, hours. Claude Code keeps this even after it deletes old transcripts.
- `~/.claude/history.jsonl`: the prompts the user typed. Used for typos, please, swears, projects and commands.
- `~/.claude/projects/**/*.jsonl`: transcripts still on disk, used only to count "You're absolutely right".
- It also reads `~/.claude-work` and `$CLAUDE_CONFIG_DIR` when they exist.

## Caveats to tell the user when they ask

- Claude Code deletes transcripts after about 30 days by default. Counts start when the stats cache started.
- The cost is an estimate at API list prices, not what they paid. Cache reads are a big part of it.
- Typos are words that are a swapped-letter version of a word they use often ("liek" for "like").
