# Claude Code Wrapped

Spotify Wrapped for Claude Code. One command shows your year: tokens, what it would have cost at API prices, your streak, your top model, your worst typo, and how many times you swore at Claude.

![Demo share card](assets/demo-card.png)

*Demo data. Yours will be worse.*

## Install

```bash
git clone https://github.com/skylerlchan/claude-code-wrapped ~/.claude/skills/claude-code-wrapped
```

Then, in Claude Code, type:

```
/claude-code-wrapped
```

Or just say "show me my Claude Code wrapped."

No Claude Code handy? Run the script directly:

```bash
python3 ~/.claude/skills/claude-code-wrapped/scripts/wrapped.py
```

## What you get

- **A full Wrapped page** that looks like a Claude Code session. It covers sessions, cost, projects, models, peak hour, your longest session, your typos and your personality type.
- **A 1200x675 share card** sized for X. It needs Chrome or Chromium installed.
- **A tweet you can post** with one click.

## Personality types

The Swarm Runner, The Typo Speedrunner, The 3 AM Shipper, The Rage Prompter, The Polite Overlord, The Context Window Maximalist and The Vibe Coder. You get the one your data fits best.

## Privacy

Everything runs on your machine. The script reads `~/.claude/stats-cache.json`, `~/.claude/history.jsonl` and your local transcripts. It sends nothing anywhere. The only network request is the page loading two Google Fonts.

## Honest numbers

Claude Code's own `/stats` counts your tokens about twice. It saves one reply as several lines (thinking, text, each tool call) and repeats the token usage on every line, and the stats cache adds them all. This tool counts each message once. For days whose transcripts Claude Code already deleted, it divides the cache by the overcount it measures on your remaining transcripts. The page shows both numbers.

## Caveats

- Claude Code deletes old transcripts after about 30 days by default. Your stats start when its stats cache started, which may be later than your first session.
- Swarm stats (subagents, parallel agents, workflows) only cover transcripts still on disk.
- The cost is an estimate at API list prices. It is not what you paid. Cache reads make up much of it.
- Python 3.8+ with no extra packages. Works on macOS and Linux.

## Options

```
--year 2026     pick a year (default: this year)
--out DIR       where to save (default: ~/claude-wrapped)
--demo          made-up numbers, for screenshots
--no-open       don't open the browser
--json          print the raw stats
```

Unofficial fan project. Not made by or affiliated with Anthropic. MIT license.
