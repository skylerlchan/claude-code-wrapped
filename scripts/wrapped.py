#!/usr/bin/env python3
"""Claude Code Wrapped: your year in Claude Code, read from local files.

Reads ~/.claude/stats-cache.json and ~/.claude/history.jsonl (and any other
Claude config dirs it finds). Nothing leaves your machine. Stdlib only.

Usage:
  python3 wrapped.py                # this year, opens the page
  python3 wrapped.py --year 2026 --out ~/Desktop --no-open
  python3 wrapped.py --demo         # made-up numbers, for screenshots
"""
import argparse, collections, datetime as dt, html, json, math, os, re, shutil
import subprocess, sys, urllib.parse, webbrowser
from pathlib import Path

REPO = "github.com/skylerlchan/claude-code-wrapped"
HOME = Path.home()

# $ per 1M tokens: (input, output, cache read). Cache writes priced at 1.25x input.
# Longest prefix wins. Unknown models are skipped in the cost estimate.
PRICES = [
    ("claude-opus-5-5", (4, 20, 0.20)), ("claude-opus-5", (5, 25, 0.50)),
    ("claude-opus-4-5", (5, 25, 0.50)), ("claude-opus-4-6", (5, 25, 0.50)),
    ("claude-opus-4-7", (5, 25, 0.50)), ("claude-opus-4-8", (5, 25, 0.50)),
    ("claude-opus-4", (15, 75, 1.50)), ("claude-fable-5-2", (8, 40, 0.20)),
    ("claude-fable-5", (10, 50, 1.00)), ("claude-mythos-5-2", (8, 40, 0.20)),
    ("claude-mythos", (10, 50, 1.00)), ("claude-sonnet-5", (2, 10, 0.20)),
    ("claude-sonnet-4", (3, 15, 0.30)), ("claude-3-7-sonnet", (3, 15, 0.30)),
    ("claude-haiku-5-5", (0.10, 0.50, 0.01)), ("claude-haiku-4-5", (1, 5, 0.10)),
    ("claude-3-5-haiku", (0.80, 4, 0.08)),
]
PRETTY = lambda m: (re.sub(r"-\d{8}$", "", m).replace("claude-", "").replace("-", " ", 1)
                    .replace("-", ".").title())

KNOWN_TYPOS = {"liek", "pelase", "plese", "wnat", "teh", "adn", "jsut", "waht", "hte",
               "taht", "thsi", "cna", "becuase", "becasue", "recieve", "seperate",
               "definately", "fucntion", "fiel", "chekc", "mkae", "amke", "nad", "yuo",
               "dont", "doesnt", "isnt", "cant", "wont", "thier", "agian", "lenght"}
NOT_TYPOS = {"dont", "doesnt", "isnt", "cant", "wont"}  # too common to be funny
STOP = set("""that this with what have just like your from they them then there their about would could should
been were will when which into make more some than also need want only does doing done dont don't it's that's what's
here even much very really still okay yeah sure thing things know think look going gonna should because where while
these those other after before again same each every over under again file files code using used know make made
being does doesn't didn't isn't aren't won't can't cant wont them they've you're i'm let's lets please thanks right
time take give tell said says show find check work works working well good great just also into onto""".split())
SWEAR = re.compile(r"\b(fuck\w*|shit\w*|wtf|damn\w*|bullshit|crap|stupid|dumb)\b", re.I)
PLEASE = re.compile(r"\b(please|pls|plz|pelase|plese|pleaes)\b", re.I)


def roots():
    seen, out = set(), []
    for p in [os.environ.get("CLAUDE_CONFIG_DIR"), HOME / ".claude", HOME / ".claude-work",
              HOME / ".config" / "claude"]:
        if not p:
            continue
        p = Path(p).expanduser()
        if p.is_dir():
            r = p.resolve()
            if r not in seen:
                seen.add(r); out.append(p)
    return out


def load_stats(rs):
    caches = []
    for r in rs:
        f = r / "stats-cache.json"
        if f.exists():
            try: caches.append(json.loads(f.read_text()))
            except Exception: pass
    if not caches:
        return None
    daily = {}
    for c in caches:
        for a in c.get("dailyActivity", []):
            d = daily.get(a["date"])
            if not d or a.get("messageCount", 0) > d.get("messageCount", 0):
                daily[a["date"]] = a
    models = {}
    for c in caches:
        for m, u in (c.get("modelUsage") or {}).items():
            cur = models.setdefault(m, {})
            for k, v in u.items():
                if isinstance(v, (int, float)):
                    cur[k] = max(cur.get(k, 0), v)
    dmt = {}
    for c in caches:
        for row in c.get("dailyModelTokens", []):
            t = sum(row.get("tokensByModel", {}).values())
            dmt[row["date"]] = max(dmt.get(row["date"], 0), t)
    big = max(caches, key=lambda c: c.get("totalMessages", 0))
    longest = max((c.get("longestSession") or {} for c in caches),
                  key=lambda s: s.get("duration", 0))
    first = min((c["firstSessionDate"] for c in caches if c.get("firstSessionDate")), default=None)
    return dict(daily=daily, models=models, dmt=dmt, hours=big.get("hourCounts") or {},
                longest=longest, first=first)


def load_history(rs):
    seen, out = set(), []
    for r in rs:
        f = r / "history.jsonl"
        if not f.exists():
            continue
        for line in f.open(errors="ignore"):
            try: h = json.loads(line)
            except Exception: continue
            key = (h.get("timestamp"), h.get("display"))
            if key in seen: continue
            seen.add(key); out.append(h)
    return out


def project_name(path):
    if not path: return None
    p = path.rstrip("/")
    m = re.search(r"/worktrees/([^/]+)/[^/]+$", p)
    if m: return m.group(1)
    if re.search(r"/(sessions|tmp|T)/[^/]+$", p) or p in (str(HOME), "/"): return None
    return os.path.basename(p)


def price(model):
    for pre, pr in sorted(PRICES, key=lambda x: -len(x[0])):
        if model.startswith(pre): return pr
    return None


def find_typos(prompts):
    words = collections.Counter(w for t in prompts for w in re.findall(r"[a-z]{3,}", t.lower()))
    dic = set()
    for f in ("/usr/share/dict/words", "/usr/dict/words"):
        if os.path.exists(f):
            dic = {w.strip().lower() for w in open(f, errors="ignore")}; break
    common = {w for w, c in words.items() if c >= 10 and (w in dic or not dic)}
    hits = []
    for w, c in words.items():
        if c < 3 or w in NOT_TYPOS: continue
        if w in KNOWN_TYPOS:
            hits.append((c, w)); continue
        if not dic or w in dic: continue
        swaps = {w[:i] + w[i + 1] + w[i] + w[i + 2:] for i in range(len(w) - 1)}
        fix = [s for s in swaps if s in common and s != w]
        if fix and c >= 5:
            hits.append((c, w))
    return [(w, c) for c, w in sorted(hits, reverse=True)[:3]]


def scan_transcripts(rs, year):
    """One pass over every transcript still on disk.

    Claude Code writes one API response as several lines (thinking, text, each
    tool call) and repeats the same usage on every line. We count each message
    id once. We also sum per line, to measure how much stats-cache.json
    overcounts (it adds every line).
    """
    dirs, seen_dir = [], set()
    cand = [r / "projects" for r in rs] + [p / "projects" for p in HOME.glob(".claude*") if p.is_dir()]
    for d in cand:
        if d.is_dir():
            rp = d.resolve()
            if rp not in seen_dir:
                seen_dir.add(rp); dirs.append(d)
    T = dict(dedup=collections.Counter(), perline=collections.Counter(), cost=collections.Counter(),
             model_tokens=collections.Counter(), model_cost=collections.Counter(), out_main=0, out_sub=0,
             agents=0, agent_bg=0, workflows=0, sendmsg=0, taskstop=0, agents_by_msg=collections.Counter(),
             absolutely_right=0, first=None, subagent_files=0, tool_names=collections.Counter())
    seen = set(); ys = str(year)
    for d in dirs:
        for f in d.rglob("*.jsonl"):
            issub = "subagents" in f.parts
            if issub: T["subagent_files"] += 1
            try: fh = f.open(errors="ignore")
            except Exception: continue
            with fh:
                for line in fh:
                    if '"assistant"' not in line: continue
                    try: e = json.loads(line)
                    except Exception: continue
                    if e.get("type") != "assistant": continue
                    ts = e.get("timestamp")
                    if not ts: continue
                    try: day = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d")
                    except Exception: continue
                    if not day.startswith(ys): continue
                    if T["first"] is None or day < T["first"]: T["first"] = day
                    m = e.get("message") or {}
                    u = m.get("usage") or {}
                    mid = m.get("id") or e.get("uuid")
                    tok = sum((u.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                           "cache_read_input_tokens", "cache_creation_input_tokens"))
                    T["perline"][day] += tok
                    for b in m.get("content") or []:
                        if not isinstance(b, dict): continue
                        if b.get("type") == "tool_use":
                            n = b.get("name", ""); T["tool_names"][n] += 1
                            if n in ("Agent", "Task"):
                                T["agents"] += 1; T["agents_by_msg"][mid] += 1
                                if (b.get("input") or {}).get("run_in_background"): T["agent_bg"] += 1
                            elif n == "Workflow": T["workflows"] += 1
                            elif n == "SendMessage": T["sendmsg"] += 1
                            elif n in ("TaskStop", "KillShell"): T["taskstop"] += 1
                        elif b.get("type") == "text" and "absolutely right" in (b.get("text") or "").lower():
                            T["absolutely_right"] += 1
                    if mid in seen: continue
                    seen.add(mid)
                    model = m.get("model") or ""
                    if model.startswith("<"): continue
                    T["dedup"][day] += tok
                    T["model_tokens"][model] += tok
                    if issub: T["out_sub"] += u.get("output_tokens") or 0
                    else: T["out_main"] += u.get("output_tokens") or 0
                    pr = price(model)
                    if pr:
                        i, o, cr = pr
                        c = ((u.get("input_tokens") or 0) * i + (u.get("output_tokens") or 0) * o +
                             (u.get("cache_read_input_tokens") or 0) * cr +
                             (u.get("cache_creation_input_tokens") or 0) * i * 1.25) / 1e6
                        T["cost"][day] += c; T["model_cost"][model] += c
    return T


def compute(year):
    rs = roots()
    st = load_stats(rs)
    hist = load_history(rs)
    if not st and not hist:
        sys.exit("No Claude Code data found in ~/.claude. Use Claude Code for a while, then run this again.")
    ys = str(year)
    days = [a for d, a in sorted((st or {}).get("daily", {}).items()) if d.startswith(ys)]
    S = {}
    S["year"] = year
    S["sessions"] = sum(a.get("sessionCount", 0) for a in days)
    S["messages"] = sum(a.get("messageCount", 0) for a in days)
    S["tools"] = sum(a.get("toolCallCount", 0) for a in days)
    S["active_days"] = len(days)
    S["first_day"] = days[0]["date"] if days else None
    ds = sorted(dt.date.fromisoformat(a["date"]) for a in days)
    best = cur = 1 if ds else 0
    for a, b in zip(ds, ds[1:]):
        cur = cur + 1 if (b - a).days == 1 else 1; best = max(best, cur)
    S["streak"] = best
    top = max(days, key=lambda a: (a.get("sessionCount", 0), a.get("messageCount", 0))) if days else None
    S["top_day"] = (top["date"], top["messageCount"], top.get("sessionCount", 0)) if top else None
    months = collections.Counter()
    for a in days: months[int(a["date"][5:7])] += a.get("messageCount", 0)
    S["months"] = [months.get(m, 0) for m in range(1, 13)]

    # --- tokens + cost, counted once per message -------------------------------
    # Transcripts give exact numbers but Claude Code deletes them after ~30 days.
    # stats-cache.json keeps every day but adds each line of a split message, so it
    # overcounts. We measure that overcount (r) on the transcripts still on disk and
    # divide the cache by it for days the transcripts no longer cover.
    T = scan_transcripts(rs, year)
    r = (sum(T["perline"].values()) / sum(T["dedup"].values())) if sum(T["dedup"].values()) else 1.0
    r = max(r, 1.0)
    models = (st or {}).get("models", {})
    dmt = (st or {}).get("dmt", {})
    cache_tok = cache_cost = 0.0
    model_rows = collections.Counter(); model_cost = collections.Counter()
    for m, u in models.items():
        t = sum(u.get(k, 0) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"))
        pr = price(m); c = 0.0
        if pr:
            i, o, cr = pr
            c = (u.get("inputTokens", 0) * i + u.get("outputTokens", 0) * o + u.get("cacheReadInputTokens", 0) * cr +
                 u.get("cacheCreationInputTokens", 0) * i * 1.25) / 1e6
        cache_tok += t; cache_cost += c; model_rows[m] = t / r; model_cost[m] = c / r
    rate = cache_cost / cache_tok if cache_tok else 0.0  # $ per cache token, model mix included
    tokens = cost = 0.0
    year_days = {d for d in dmt if d.startswith(ys)} | set(T["dedup"])
    for d in year_days:
        exact = T["dedup"].get(d, 0); est = dmt.get(d, 0) / r
        if est > exact:
            tokens += est; cost += T["cost"].get(d, 0) + (est - exact) * rate
        else:
            tokens += exact; cost += T["cost"].get(d, 0)
    # days before dailyModelTokens existed: only all-time totals remain
    early = max(cache_tok - sum(dmt.values()), 0) / r
    if st and st.get("first") and st["first"][:4] == ys and early > 0:
        tokens += early; cost += early * rate
    for m, t in T["model_tokens"].items():
        model_rows[m] = max(model_rows[m], t)
    rows = sorted(((t, PRETTY(m), 0) for m, t in model_rows.items() if m.startswith("claude") and t > 0), reverse=True)
    S["models"] = rows[:5]; S["n_models"] = len(rows)
    S["tokens"] = tokens; S["cost"] = cost; S["overcount"] = r
    S["stats_tokens"] = sum(v for d, v in dmt.items() if d.startswith(ys)) + (
        max(cache_tok - sum(dmt.values()), 0) if st and st.get("first") and st["first"][:4] == ys else 0)
    S["written"] = sum(u.get("outputTokens", 0) for u in models.values()) / r

    # --- swarm (only transcripts still on disk) --------------------------------
    abm = T["agents_by_msg"]
    S["agents"] = T["agents"]; S["agent_bg"] = T["agent_bg"]; S["workflows"] = T["workflows"]
    S["sendmsg"] = T["sendmsg"]; S["taskstop"] = T["taskstop"]
    S["max_parallel"] = max(abm.values()) if abm else 0
    S["fanouts"] = sum(1 for v in abm.values() if v >= 5)
    out_all = T["out_main"] + T["out_sub"]
    S["sub_share"] = T["out_sub"] / out_all if out_all else 0
    S["swarm_since"] = T["first"]
    S["shell"] = T["tool_names"].get("Bash", 0)
    S["absolutely_right_tx"] = T["absolutely_right"]

    hours = (st or {}).get("hours", {})
    S["hours"] = [int(hours.get(str(h), hours.get(h, 0)) or 0) for h in range(24)]
    S["peak_hour"] = max(range(24), key=lambda h: S["hours"][h]) if any(S["hours"]) else 13
    S["night"] = sum(S["hours"][0:5])
    lg = (st or {}).get("longest") or {}
    S["longest_days"] = lg.get("duration", 0) / 864e5
    S["longest_msgs"] = lg.get("messageCount", 0)

    # prompts
    H = [h for h in hist if dt.datetime.fromtimestamp(h.get("timestamp", 0) / 1000).year == year]
    P = [h.get("display", "") for h in H]
    real = [p for p in P if not p.startswith("/")]
    S["prompts"] = len(P)
    S["words"] = sum(len(p.split()) for p in real)
    S["typos"] = find_typos(real)
    S["please"] = sum(len(PLEASE.findall(p)) for p in real)
    S["thanks"] = sum(1 for p in real if re.search(r"\b(thanks|thank you|thx|ty)\b", p, re.I))
    S["swears"] = sum(len(SWEAR.findall(p)) for p in real)
    S["caps"] = sum(1 for p in real if len(p.split()) >= 3 and sum(c.isupper() for c in p) > 0.6 * sum(c.isalpha() for c in p) > 8)
    S["why"] = sum(1 for p in real if re.search(r"\bwhy\b", p, re.I))
    S["no"] = sum(1 for p in real if re.match(r"\s*(no+|wait|stop|nope|undo)\b", p, re.I))
    S["fix"] = sum(1 for p in real if re.search(r"\bfix\b", p, re.I))
    S["still"] = sum(1 for p in real if re.search(r"\bstill (broken|not|doesn|isn|failing|wrong)", p, re.I))
    S["longest_prompt"] = max((len(p.split()) for p in real), default=0)
    wd = collections.Counter(dt.datetime.fromtimestamp(h["timestamp"] / 1000).strftime("%A") for h in H)
    S["weekday"] = wd.most_common(1)[0][0] if wd else "Tuesday"
    S["commands"] = collections.Counter(p.split()[0] for p in P if re.match(r"^/[a-z][\w:-]*$", p.split()[0] if p.split() else ""))
    S["commands"] = S["commands"].most_common(5)
    pc = collections.Counter(n for n in (project_name(h.get("project")) for h in H) if n)
    S["projects"] = pc.most_common(5)
    S["n_projects"] = len(pc)
    S["absolutely_right"] = S.pop("absolutely_right_tx")

    # project trading cards + graveyard
    info = {}
    for h in H:
        n = project_name(h.get("project"))
        if not n: continue
        t = h["timestamp"] / 1000
        i = info.setdefault(n, {"prompts": 0, "first": t, "last": t, "days": set()})
        i["prompts"] += 1; i["first"] = min(i["first"], t); i["last"] = max(i["last"], t)
        i["days"].add(dt.date.fromtimestamp(t))
    now = max((h["timestamp"] / 1000 for h in H), default=0)
    raw = {n: i["prompts"] * len(i["days"]) for n, i in info.items()}
    top_raw = max(raw.values(), default=1)
    S["cards"] = [dict(name=n, prompts=i["prompts"], days=len(i["days"]),
                       first=dt.date.fromtimestamp(i["first"]).strftime("%b %-d"),
                       power=max(1, round(1000 * math.log1p(raw[n]) / math.log1p(top_raw))))
                  for n, i in sorted(info.items(), key=lambda x: -raw[x[0]])[:4]]
    S["graveyard"] = [dict(name=n, prompts=i["prompts"], last=dt.date.fromtimestamp(i["last"]).strftime("%b %-d"))
                      for n, i in sorted(info.items(), key=lambda x: -x[1]["prompts"])
                      if i["prompts"] >= 15 and now - i["last"] > 30 * 86400][:3]
    # word of the year
    wc = collections.Counter(w for p in real for w in re.findall(r"[a-z]{4,}", p.lower()))
    typo_words = {w for w, _ in S["typos"]}
    S["word"] = next(((w, c) for w, c in wc.most_common(400) if w not in STOP and w not in typo_words), ("code", 0))
    # most unhinged prompt
    def unhinged(p):
        letters = sum(c.isalpha() for c in p) or 1
        return (3 * sum(c.isupper() for c in p) / letters + 2 * len(SWEAR.findall(p)) + p.count("?") * 0.5 +
                p.count("!") * 0.7 + (1 if re.search(r"\b(why|still|again|wtf)\b", p, re.I) else 0) +
                (1 if re.match(r"\s*(no+|stop|wait)\b", p, re.I) else 0))
    short = [p.strip() for p in real if 18 <= len(p.strip()) <= 150 and "\n" not in p.strip() and "[Pasted" not in p]
    S["unhinged"] = max(short, key=unhinged) if short else ""
    # most different sessions you typed into within one 15-minute window
    buckets = collections.defaultdict(set); per_day = collections.defaultdict(set)
    for h in H:
        if not h.get("sessionId"): continue
        buckets[h["timestamp"] // 900000].add(h["sessionId"])
        per_day[dt.datetime.fromtimestamp(h["timestamp"] / 1000).date()].add(h["sessionId"])
    if buckets:
        k = max(buckets, key=lambda k: len(buckets[k]))
        S["peak_concurrent"] = len(buckets[k])
        S["peak_concurrent_at"] = dt.datetime.fromtimestamp(k * 900).strftime("%b %-d, %-I:%M %p")
    else:
        S["peak_concurrent"], S["peak_concurrent_at"] = 0, ""
    S["max_sessions_day"] = max((len(v) for v in per_day.values()), default=0)
    return S


def demo(year):
    return dict(year=year, sessions=3141, messages=271828, tools=86400, active_days=211, first_day=f"{year}-01-03",
                streak=42, top_day=(f"{year}-03-14", 9001, 77), months=[9, 14, 22, 30, 26, 18, 21, 35, 41, 28, 33, 12],
                models=[(9.1e9, "Opus 5.5", 9100), (4.2e9, "Fable 5.2", 6200), (1.3e9, "Sonnet 5.5", 900)],
                n_models=6, tokens=14.6e9, written=210e6, cost=16420, hours=[30, 22, 15, 9, 6, 4, 8, 15, 40, 70, 90, 85,
                80, 95, 100, 92, 88, 70, 55, 50, 60, 66, 52, 41], peak_hour=14, night=82, longest_days=6.2,
                longest_msgs=1204, prompts=5120, words=88000, typos=[("teh", 97), ("adn", 61), ("jsut", 40)],
                please=412, thanks=133, swears=58, caps=21, why=377, no=290, fix=640, still=188, longest_prompt=1902,
                weekday="Wednesday", commands=[("/clear", 211), ("/model", 98), ("/compact", 64), ("/resume", 40)],
                projects=[("side-project", 1404), ("startup", 990), ("homework", 512), ("dotfiles", 211), ("blog", 98)],
                n_projects=23, absolutely_right=1337, word=("actually", 1204), agents=412, max_parallel=8, fanouts=19,
                agent_bg=120, workflows=14, sendmsg=33, taskstop=21, sub_share=0.31, peak_concurrent=7,
                peak_concurrent_at="Mar 14, 1:45 AM", swarm_since=f"{year}-11-01", stats_tokens=29.9e9, overcount=2.05,
                cards=[dict(name="side-project", prompts=1404, days=88, first="Jan 3", power=1000),
                       dict(name="startup", prompts=990, days=61, first="Feb 9", power=921),
                       dict(name="homework", prompts=512, days=40, first="Sep 2", power=812)],
                graveyard=[dict(name="crypto-bot-v3", prompts=211, last="Mar 14")],
                unhinged="why is it STILL doing the thing i told you not to do 4 times")


PERSONAS = [
    # key, label, blurb, score(S)
    ("swarm", "The Swarm Runner", "You don't have a conversation with Claude. You run a fleet. Up to {mp} agents at once, {spd:.0f} sessions on an average day.",
     lambda S: max((S["sessions"] / max(S["active_days"], 1)) / 15, S.get("max_parallel", 0) / 6, S.get("agents", 0) / 300)),
    ("typo", "The Typo Speedrunner", "You type faster than you spell. Claude understood \"{typo}\" {typo_n:,} times and never said a word.",
     lambda S: min((S["typos"][0][1] if S["typos"] else 0) / 60, 3)),
    ("night", "The 3 AM Shipper", "{night:,} sessions started between midnight and 5 AM. Your commits have a bedtime. You don't.",
     lambda S: (S["night"] / max(sum(S["hours"]), 1)) / 0.12),
    ("rage", "The Rage Prompter", "You swore at Claude {swears:,} times. It apologized every single time.",
     lambda S: (S["swears"] / max(S["prompts"], 1) * 1000) / 12),
    ("polite", "The Polite Overlord", "You said please {please:,} times. When the robots take over, you're on the safe list.",
     lambda S: (S["please"] / max(S["prompts"], 1) * 1000) / 40),
    ("marathon", "The Context Window Maximalist", "Your longest session ran {ld:.0f} days. Auto-compact fears you.",
     lambda S: min(S["longest_days"] / 7, 1.5)),
    ("vibe", "The Vibe Coder", "You described the vibe. Claude wrote the code. {tools:,} tool calls later, it shipped.",
     lambda S: 0.9),
]


def dev_status(S):
    tot = S["tokens"] or 1
    ms = S["models"]
    if not ms: return "Single", "No models. Respect."
    a = ms[0]; sa = a[0] / tot
    b = ms[1] if len(ms) > 1 else None; sb = b[0] / tot if b else 0
    if sa >= 0.6: return f"Married to {a[1]}", f"{sa:.0%} of your tokens went to one model. You know what you like."
    if b and sb >= 0.15 and sa - sb < 0.15: return f"Love triangle", f"{a[1]} and {b[1]}, almost tied. Neither knows about the other."
    if S["n_models"] >= 6: return "It's complicated", f"{S['n_models']} models this year. {a[1]} got {sa:.0%}. The rest got your /model switches."
    return f"Dating {a[1]}", f"{sa:.0%} of your tokens. It's getting serious."


COMMITS = {"swarm": "feat: spawn {mp} agents to fix one bug", "typo": 'fix: tpyos (closes #{typo_n})',
           "night": "chore: commit at 3am, again", "rage": "fix: it. (it is still broken)",
           "polite": "docs: say please one more time", "marathon": "refactor: never close the session",
           "vibe": "feat: vibes"}


def fmt_big(n):
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= div: return f"{n / div:.1f}{suf}".replace(".0", "")
    return f"{int(n)}"


def hour_label(h):
    return "12 AM" if h == 0 else "12 PM" if h == 12 else f"{h % 12} {'AM' if h < 12 else 'PM'}"


def build(S):
    e = html.escape
    score = [(f(S), k, l, b) for k, l, b, f in PERSONAS]
    score.sort(reverse=True)
    _, pkey, plabel, pblurb = score[0]
    typo, typo_n = (S["typos"][0] if S["typos"] else ("", 0))
    pblurb = pblurb.format(spd=S["sessions"] / max(S["active_days"], 1), typo=typo, typo_n=typo_n, night=S["night"],
                           swears=S["swears"], please=S["please"], ld=S["longest_days"], tools=S["tools"], mp=S.get("max_parallel", 0))
    tweet_lines = [f"my claude code wrapped {S['year']}:", ""]
    tweet_lines.append(f"{fmt_big(S['tokens'])} tokens")
    if S["cost"] >= 100:
        if S.get("plan"):
            mu = max(1, dt.date.today().month - int((S.get("first_day") or "2000-01")[5:7]) + 1)
            tweet_lines.append(f"~${S['cost']:,.0f} of claude at API prices, on a ${S['plan']:,.0f}/mo plan")
        else:
            tweet_lines.append(f"~${S['cost']:,.0f} at API prices")
    tweet_lines.append(f"{S['sessions']:,} sessions, {S['streak']}-day streak")
    if S.get("max_parallel", 0) >= 3: tweet_lines.append(f"{S['agents']:,} subagents, up to {S['max_parallel']} running at once")
    ar = S["absolutely_right"]
    if ar: tweet_lines.append(f"claude said \"you're absolutely right\" {'only ' if ar < 50 else ''}{ar:,} times" + (" (growth)" if ar < 50 else ""))
    st_label, _ = dev_status(S)
    w_, wn_ = S.get("word", ("", 0))
    if wn_: tweet_lines.append(f"word of the year: \"{w_}\" ({wn_:,}x)")
    tweet_lines += [f"relationship status: {st_label.lower()}", f"personality: {plabel}", "", f"get yours: {REPO}", "@claudeai"]
    tweet = "\n".join(tweet_lines)
    intent = "https://x.com/intent/post?text=" + urllib.parse.quote(tweet)

    mx = max(S["months"]) or 1
    mnames = "JFMAMJJASOND"
    months = "".join(
        f'<div class="mb{" hi" if v == mx else ""}"><i style="height:{max(v / mx * 100, 1.5):.0f}%"></i><span>{mnames[i]}</span></div>'
        for i, v in enumerate(S["months"]))
    hx = max(S["hours"]) or 1
    hours = "".join(f'<i class="{"pk" if h == S["peak_hour"] else ""}" style="height:{max(v / hx * 100, 2):.0f}%"></i>'
                    for h, v in enumerate(S["hours"]))
    tmax = S["models"][0][0] if S["models"] else 1
    models = "".join(
        f'<div class="bar"><span class="bn">{e(n)}</span><span class="bt"><i style="width:{t / tmax * 100:.0f}%"></i></span><span class="bv">{fmt_big(t)}</span></div>'
        for t, n, c in S["models"])
    todos = "".join(
        f'<li><span class="chk">☒</span> <s>{e(n)}</s> <span class="dim">· {c:,} prompts</span></li>' for n, c in S["projects"])
    cmds = " ".join(f'<span class="chip">{e(c)} <b>{n}</b></span>' for c, n in S["commands"])
    typos = "".join(f'<span class="typo">{e(w)}<em>{c}×</em></span>' for w, c in S["typos"])

    status, status_blurb = dev_status(S)
    commit = COMMITS.get(pkey, "feat: everything").format(mp=S.get("max_parallel", 0), typo_n=typo_n)
    cards = "".join(
        f'<div class="tc"><div class="tct"><span class="dim">#{i + 1}</span><span class="pw">{c["power"]}<small>/1000</small></span></div>'
        f'<div class="tcn">{e(c["name"])}</div><div class="dim tcm">{c["prompts"]:,} prompts · {c["days"]} days · since {c["first"]}</div>'
        f'<div class="tcb"><i style="width:{c["power"] / 10:.0f}%"></i></div><div class="dim tcm">Ship Power</div></div>'
        for i, c in enumerate(S.get("cards", [])))
    grave = "".join(f'<li><span class="dim">†</span> <b>{e(g["name"])}</b> <span class="dim">· {g["prompts"]:,} prompts · last seen {g["last"]}</span></li>'
                    for g in S.get("graveyard", []))
    grave_block = (f'<div class="turn"><div class="tool"><span class="dot dead">●</span><span><b>Graveyard</b>(projects you stopped talking about)</span></div>'
                   f'<ul class="todo">{grave}</ul><div class="res">Gone, but still in node_modules.</div></div>') if grave else ""
    word, word_n = S.get("word", ("code", 0))
    unh = S.get("unhinged", "")
    unh_block = (f'<div class="turn"><div class="tool"><span class="dot warn">●</span><span><b>Your most unhinged prompt</b></span></div>'
                 f'<div class="prompt big-prompt">{e(unh)}</div><div class="res">Claude replied. Politely.</div></div>') if unh else ""
    funny = []
    if S["absolutely_right"]: funny.append((S["absolutely_right"], "times Claude said “You're absolutely right”" + (". Only. Growth." if S["absolutely_right"] < 50 else "")))
    if S["please"]: funny.append((S["please"], "times you said please"))
    if S["swears"]: funny.append((S["swears"], "times you swore at it"))
    if S["why"]: funny.append((S["why"], "prompts asking “why”"))
    if S["no"]: funny.append((S["no"], "prompts that began with “no” or “wait”"))
    if S["still"]: funny.append((S["still"], "times it was “still broken”"))
    if S["caps"]: funny.append((S["caps"], "prompts in ALL CAPS"))
    if S["thanks"]: funny.append((S["thanks"], "thank-yous"))
    funny_html = "".join(f'<div class="fs"><b>{n:,}</b><span>{e(l)}</span></div>' for n, l in funny[:6])

    months_used = len({d[:7] for d in [S.get("first_day") or ""] if d}) and max(1, (dt.date.today().month - int((S.get("first_day") or "2000-01")[5:7]) + 1))
    paid = S.get("plan", 0) * months_used
    plan_txt = (f'You paid about ${paid:,.0f} for it. That\'s {S["cost"] / paid:,.0f}x. ' if paid else "")
    cost_line = (f'<div class="huge accent">${S["cost"]:,.0f}</div><p class="dim">{plan_txt}What {fmt_big(S["tokens"])} tokens would cost at API list prices. '
                 f'Each message counted once, cache reads included. Your subscription took that hit for you.</p>') if S["cost"] >= 1 else ""
    top_day = S["top_day"]
    top_day_txt = (f"Your biggest day was {dt.date.fromisoformat(top_day[0]).strftime('%B %-d')}: "
                   f"{top_day[2]:,} sessions started.") if top_day else ""
    first_txt = dt.date.fromisoformat(S["first_day"]).strftime("%B %-d") if S["first_day"] else "January"

    V = dict(
        YEAR=str(S["year"]), SESSIONS=f"{S['sessions']:,}", MESSAGES=f"{S['messages']:,}", TOOLS=f"{S['tools']:,}",
        DAYS=f"{S['active_days']}", STREAK=f"{S['streak']}", TOKENS=fmt_big(S["tokens"]), WRITTEN=fmt_big(S["written"]),
        COST_BLOCK=cost_line, TOPDAY=e(top_day_txt), MONTHS=months, HOURS=hours, PEAK=hour_label(S["peak_hour"]),
        WEEKDAY=S["weekday"], NIGHT=f"{S['night']:,}", MODELS=models, NMODELS=str(S["n_models"]),
        TOPMODEL=e(S["models"][0][1]) if S["models"] else "Claude", TODOS=todos, NPROJ=str(S["n_projects"]),
        TOPPROJ=e(S["projects"][0][0]) if S["projects"] else "everything", CMDS=cmds, TYPOS=typos,
        WORDS=f"{S['words']:,}", PROMPTS=f"{S['prompts']:,}", FUNNY=funny_html, LONGD=f"{S['longest_days']:.1f}",
        LONGM=f"{S['longest_msgs']:,}", PLABEL=e(plabel), PBLURB=e(pblurb), TWEET=e(tweet), INTENT=e(intent),
        REPO=REPO, FIRST=first_txt, NOVELS=f"{S['words'] / 90000:.1f}",
        TYPOLINE=(f"Your signature spellings:" if S["typos"] else "Zero typos found. Suspicious."),
        LONGP=f"{S['longest_prompt']:,}",
        STATS_TOKENS=fmt_big(S.get("stats_tokens", 0)), OVER=f'{S.get("overcount", 1):.1f}',
        OVERBLOCK=(OVERCOUNT_HTML if S.get("overcount", 1) >= 1.2 and S.get("stats_tokens", 0) > S["tokens"] * 1.1 else ""),
        SWARMBLOCK=(SWARM_HTML if S.get("agents", 0) > 0 else ""),
        AGENTS=f'{S.get("agents", 0):,}', MAXPAR=str(S.get("max_parallel", 0)), FANOUTS=str(S.get("fanouts", 0)),
        BG=f'{S.get("agent_bg", 0):,}', WF=str(S.get("workflows", 0)), SENDMSG=str(S.get("sendmsg", 0)),
        KILLED=str(S.get("taskstop", 0)), SUBSHARE=f'{S.get("sub_share", 0) * 100:.0f}%',
        PEAKC=str(S.get("peak_concurrent", 0)), PEAKCAT=S.get("peak_concurrent_at", ""),
        MAXDAY=str(S.get("max_sessions_day", 0)), SHELL=f'{S.get("shell", 0):,}',
        SWARMSINCE=(dt.date.fromisoformat(S["swarm_since"]).strftime("%B %-d") if S.get("swarm_since") else "the start"),
        STATUS=e(status), STATUSBLURB=e(status_blurb), COMMIT=e(commit), CARDS=cards, GRAVE=grave_block,
        WORD=e(word), WORDN=f"{word_n:,}", UNHINGED=unh_block,
        CARD_EXTRA=(f'{S.get("max_parallel")} agents at once' if S.get("max_parallel", 0) >= 3 else f'{S["streak"]}-day streak'),
        CARD_TYPO=(f'<div><b>“{e(typo)}”</b><span>top typo · {typo_n}×</span></div>' if typo else
                   f'<div><b>{S["streak"]}</b><span>day streak</span></div>'),
    )
    page = PAGE
    for _ in range(2):
        for k, v in V.items(): page = page.replace("{{" + k + "}}", v)
    card = CARD
    for k, v in V.items(): card = card.replace("{{" + k + "}}", v)
    return page, card, tweet


FONTS = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700;800&family=Instrument+Serif:ital@0;1&display=swap">'
BASE_CSS = """
:root{--bg:#1c1a17;--panel:#24211d;--line:#3a352f;--fg:#ece6dc;--dim:#9a9187;--accent:#d97757;--ok:#7cc287;--warn:#e5b450;
--mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,monospace;--serif:"Instrument Serif",Georgia,serif;color-scheme:dark}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font-family:var(--mono);font-size:15px;line-height:1.55}
.accent{color:var(--accent)}.dim{color:var(--dim)}
"""

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Claude Code Wrapped {{YEAR}}</title>""" + FONTS + """<style>""" + BASE_CSS + """
.wrap{max-width:860px;margin:0 auto;padding-block:40px 80px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));display:flex;flex-direction:column;gap:34px}
.welcome{border:1px solid var(--accent);border-radius:10px;padding:18px 22px;display:flex;flex-direction:column;gap:6px}
.welcome .t{font-weight:700}.welcome .t .accent{margin-right:8px}
.turn{display:flex;flex-direction:column;gap:12px}
.prompt{background:var(--panel);border-left:2px solid var(--dim);padding:10px 14px;border-radius:4px;color:var(--fg)}
.prompt::before{content:"> ";color:var(--dim)}
.tool{display:flex;gap:10px;align-items:baseline}.tool .dot{color:var(--ok)}.tool .dot.warn{color:var(--warn)}.tool b{font-weight:700}
.res{padding-left:22px;color:var(--dim);position:relative}.res::before{content:"⎿";position:absolute;left:2px}
.say{display:flex;gap:10px}.say .dot{color:var(--fg)}
.huge{font-family:var(--serif);font-size:clamp(64px,16vw,150px);line-height:.9;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.big{font-family:var(--serif);font-size:clamp(40px,8vw,72px);line-height:1}
h2{font-family:var(--serif);font-weight:400;font-size:clamp(34px,6vw,56px);line-height:1.02;margin:0;text-wrap:balance}
h2 em{color:var(--accent)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,170px),1fr));gap:16px}
.stats div{border-top:1px solid var(--line);padding-top:10px}.stats b{display:block;font-family:var(--serif);font-weight:400;font-size:40px;line-height:1.05;font-variant-numeric:tabular-nums}
.stats span{color:var(--dim);font-size:13px}
.months{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:6px;height:170px;align-items:end}
.mb{height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:6px}
.mb i{display:block;width:100%;background:var(--line);border-radius:3px 3px 0 0}.mb.hi i{background:var(--accent)}.mb span{font-size:11px;color:var(--dim)}
.hours{display:grid;grid-template-columns:repeat(24,minmax(0,1fr));gap:3px;height:110px;align-items:end}
.hours i{display:block;background:var(--line);border-radius:2px 2px 0 0}.hours i.pk{background:var(--accent)}
.axis{display:flex;justify-content:space-between;font-size:11px;color:var(--dim)}
.bar{display:grid;grid-template-columns:9em minmax(0,1fr) 4.5em;gap:12px;align-items:center}
.bt{height:14px;background:var(--panel);border-radius:3px;overflow:hidden}.bt i{display:block;height:100%;background:var(--accent)}
.bv{text-align:right;font-variant-numeric:tabular-nums;color:var(--dim)}
ul.todo{list-style:none;margin:0;padding:0 0 0 22px;display:flex;flex-direction:column;gap:6px}
.chk{color:var(--ok)}s{text-decoration-color:var(--dim)}
.chip{display:inline-block;border:1px solid var(--line);border-radius:6px;padding:4px 10px;margin:0 6px 6px 0}.chip b{color:var(--accent)}
.typo{display:inline-flex;gap:10px;align-items:baseline;background:var(--fg);color:var(--bg);border-radius:999px;padding:8px 18px;margin:0 8px 8px 0;font-weight:800;font-size:clamp(20px,3.4vw,30px)}
.typo em{font-style:normal;font-weight:400;font-size:13px}
.funny{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:14px}
.fs{background:var(--panel);border-radius:8px;padding:14px 16px;display:flex;flex-direction:column}
.fs b{font-family:var(--serif);font-weight:400;font-size:42px;line-height:1;color:var(--accent);font-variant-numeric:tabular-nums}.fs span{color:var(--dim);font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:12px}
.tc{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;display:flex;flex-direction:column;gap:6px}
.tct{display:flex;justify-content:space-between;align-items:baseline}.pw{font-family:var(--serif);font-size:34px;color:var(--accent);line-height:1}.pw small{font-family:var(--mono);font-size:11px;color:var(--dim)}
.tcn{font-weight:700;font-size:17px;overflow-wrap:anywhere}.tcm{font-size:12px}.tcb{height:6px;background:var(--line);border-radius:3px;overflow:hidden}.tcb i{display:block;height:100%;background:var(--accent)}
.big-prompt{font-size:clamp(17px,2.6vw,22px);line-height:1.4;overflow-wrap:anywhere}
.commit{background:var(--panel);border-radius:8px;padding:14px 16px;font-size:clamp(15px,2.4vw,20px);color:var(--ok);overflow-wrap:anywhere}
.tool .dot.dead{color:var(--dim)}
.perm{border:1px solid var(--warn);border-radius:10px;padding:20px 22px;display:flex;flex-direction:column;gap:12px}
.perm .q{color:var(--warn);font-weight:700}.perm ol{margin:0;padding-left:0;list-style:none;display:flex;flex-direction:column;gap:4px}
.perm li.sel{color:var(--accent)}.perm li.sel::before{content:"❯ "}.perm li:not(.sel){padding-left:2ch}
.share{display:flex;flex-direction:column;gap:12px}
.share pre{white-space:pre-wrap;background:var(--panel);border-radius:8px;padding:14px 16px;margin:0;font:inherit;font-size:14px}
.btns{display:flex;flex-wrap:wrap;gap:10px}
.btn{font:inherit;font-weight:700;background:var(--accent);color:#1c1a17;border:0;border-radius:8px;padding:10px 18px;cursor:pointer;text-decoration:none}
.btn.ghost{background:transparent;color:var(--fg);border:1px solid var(--line)}
.btn:focus-visible{outline:2px solid var(--fg);outline-offset:2px}
.status{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;color:var(--dim);font-size:12px;border-top:1px solid var(--line);padding-top:12px}
@media (prefers-reduced-motion:no-preference){.turn{animation:in .5s ease both}@keyframes in{from{transform:translateY(8px)}to{transform:none}}}
</style></head><body><div class="wrap">

<div class="welcome"><div class="t"><span class="accent">✻</span>Welcome to Claude Code Wrapped {{YEAR}}</div>
<div class="dim">/help for help, /wrapped for your year</div><div class="dim">cwd: ~/your-entire-{{YEAR}}</div></div>

<div class="turn"><div class="prompt">/wrapped</div>
<div class="tool"><span class="dot">●</span><span><b>Read</b>(~/.claude/stats-cache.json)</span></div>
<div class="res">Read {{SESSIONS}} sessions since {{FIRST}} (ctrl+o to expand)</div>
<div class="say"><span class="dot">●</span><span>Okay. I have looked at your year. We need to talk.</span></div></div>

<div class="turn"><div class="huge">{{SESSIONS}}</div><h2>sessions. You opened me on <em>{{DAYS}}</em> different days.</h2>
<div class="stats"><div><b>{{TOOLS}}</b><span>tool calls</span></div>
<div><b>{{PROMPTS}}</b><span>prompts you typed</span></div><div><b>{{STREAK}}</b><span>day streak</span></div></div></div>

<div class="turn"><div class="tool"><span class="dot">●</span><span><b>Bash</b>(estimate --what-if-you-paid-api-prices)</span></div>
{{COST_BLOCK}}
<div class="stats"><div><b>{{TOKENS}}</b><span>tokens read and written</span></div><div><b>{{WRITTEN}}</b><span>tokens I wrote for you</span></div></div></div>
{{OVERBLOCK}}

<div class="turn"><div class="tool"><span class="dot">●</span><span><b>Update Todos</b></span></div>
<h2>Your #1 project was <em>{{TOPPROJ}}</em>.</h2><div class="cards">{{CARDS}}</div>
<div class="res">{{NPROJ}} projects total. Some of them were finished.</div></div>
{{GRAVE}}

<div class="turn"><div class="tool"><span class="dot">●</span><span><b>/model</b> history</span></div>
<h2>On repeat: <em>{{TOPMODEL}}</em>.</h2><div style="display:flex;flex-direction:column;gap:10px">{{MODELS}}</div>
<div class="res">You tried {{NMODELS}} models this year.</div></div>
<div class="turn"><div class="dim">Relationship status</div><div class="huge">{{STATUS}}</div><p class="dim">{{STATUSBLURB}}</p></div>

<div class="turn"><h2>Activity by month.</h2><div class="months" role="img" aria-label="Activity per month">{{MONTHS}}</div>
<div class="res">{{TOPDAY}}</div></div>

<div class="turn"><h2>Peak hour: <em>{{PEAK}}</em>. Favorite day: {{WEEKDAY}}.</h2>
<div class="hours" role="img" aria-label="Sessions by hour of day">{{HOURS}}</div><div class="axis"><span>12a</span><span>6a</span><span>12p</span><span>6p</span><span>11p</span></div>
<div class="res">{{NIGHT}} sessions started between midnight and 5 AM. I don't sleep. Apparently neither do you.</div></div>

{{SWARMBLOCK}}
<div class="turn"><div class="tool"><span class="dot">●</span><span><b>Context</b> left until auto-compact: 0%</span></div>
<div class="huge">{{LONGD}} days</div><h2>Your longest session. You never closed the tab.</h2></div>

<div class="turn"><div class="tool"><span class="dot">●</span><span><b>Grep</b>(pattern: "your prompts")</span></div>
<div class="big">{{WORDS}} words</div><p class="dim">That's {{NOVELS}} novels of instructions. Your longest prompt was {{LONGP}} words. {{TYPOLINE}}</p>
<div>{{TYPOS}}</div>
<h2>Word of the year: <em>“{{WORD}}”</em>. You said it {{WORDN}} times.</h2>
<div class="funny">{{FUNNY}}</div></div>
{{UNHINGED}}

<div class="turn"><div class="tool"><span class="dot">●</span><span><b>Most-used commands</b></span></div><div>{{CMDS}}</div></div>

<div class="turn"><div class="perm"><div class="dim">Your {{YEAR}} Claude Code personality</div>
<h2>{{PLABEL}}</h2><p style="margin:0">{{PBLURB}}</p>
<div class="q">Do you want to proceed into {{YEAR_NEXT}}?</div>
<ol><li class="sel">1. Yes</li><li>2. Yes, and don't ask again</li><li>3. No, and tell Claude what to do differently (esc)</li></ol></div></div>

<div class="turn"><div class="tool"><span class="dot">●</span><span><b>Bash</b>(git commit your year)</span></div>
<div class="commit">git commit -m "{{COMMIT}}"</div></div>

<div class="turn share"><h2>Share it.</h2><pre id="tweet">{{TWEET}}</pre>
<div class="btns"><a class="btn" href="{{INTENT}}" target="_blank" rel="noopener">Post on X</a>
<button class="btn ghost" id="copy" type="button">Copy text</button></div>
<div class="res">Attach card-{{YEAR}}.png from the same folder. It is sized for X.</div></div>

<div class="status"><span>Made with claude-code-wrapped · {{REPO}}</span><span>Unofficial fan project. Not made by Anthropic. Everything ran on your machine.</span></div>
</div><script>
document.getElementById('copy').addEventListener('click',function(){var t=document.getElementById('tweet').innerText;
navigator.clipboard&&navigator.clipboard.writeText(t).then(()=>{this.textContent='Copied'});});
</script></body></html>"""

CARD = """<!doctype html><html><head><meta charset="utf-8">""" + FONTS + """<style>""" + BASE_CSS + """
html,body{width:1200px;height:675px;overflow:hidden}
.c{width:1200px;height:675px;padding:52px 64px;display:flex;flex-direction:column;justify-content:space-between;
background:radial-gradient(900px 500px at 100% 0%,rgba(217,119,87,.28),transparent 60%),var(--bg)}
.top{display:flex;justify-content:space-between;align-items:center;font-size:20px}
.top b .accent{margin-right:10px}
.hero{font-family:var(--serif);font-size:140px;line-height:.85;letter-spacing:-.02em}
.sub{font-size:22px;color:var(--dim);margin-top:10px}
.row{display:grid;grid-template-columns:1.25fr 1fr 1fr;gap:28px;border-top:1px solid var(--line);padding-top:22px}
.row div{display:flex;flex-direction:column;min-width:0}.row b{font-family:var(--serif);font-weight:400;font-size:38px;line-height:1.05;color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.row span{color:var(--dim);font-size:15px}
.p{font-size:21px;color:var(--ok)}
</style></head><body><div class="c">
<div class="top"><b><span class="accent">✻</span>Claude Code Wrapped {{YEAR}}</b><span class="dim">{{REPO}}</span></div>
<div><div class="hero"><span class="accent">{{COST_SHORT}}</span> of Claude</div><div class="sub">{{TOKENS}} tokens at API prices · {{SESSIONS}} sessions · {{CARD_EXTRA}}</div></div>
<div class="row"><div><b>{{PLABEL}}</b><span>personality</span></div><div><b>{{STATUS}}</b><span>relationship status</span></div>
<div><b>“{{WORD}}”</b><span>word of the year · {{WORDN}}×</span></div></div>
<div class="p">$ git commit -m "{{COMMIT}}"</div>
</div></body></html>"""


OVERCOUNT_HTML = """<div class="turn"><div class="tool"><span class="dot warn">●</span><span><b>Fact check</b>(/stats)</span></div>
<h2>Your /stats says <em>{{STATS_TOKENS}}</em>. The real number is {{TOKENS}}.</h2>
<div class="res">Claude Code saves one reply as several lines and repeats the token count on each one. /stats adds them all up, so it counts your tokens {{OVER}}x. Every number on this page counts each message once.</div></div>"""

SWARM_HTML = """<div class="turn"><div class="tool"><span class="dot">●</span><span><b>Agent</b>(count your swarm)</span></div>
<h2>You launched <em>{{AGENTS}}</em> subagents. Up to {{MAXPAR}} at once.</h2>
<div class="stats"><div><b>{{MAXPAR}}</b><span>agents from a single message</span></div><div><b>{{FANOUTS}}</b><span>times you fanned out to 5 or more</span></div>
<div><b>{{BG}}</b><span>agents sent to the background</span></div><div><b>{{WF}}</b><span>multi-agent workflows</span></div>
<div><b>{{SENDMSG}}</b><span>messages your agents sent each other</span></div><div><b>{{KILLED}}</b><span>agents you had to kill</span></div>
<div><b>{{PEAKC}}</b><span>sessions you typed into within 15 minutes ({{PEAKCAT}})</span></div><div><b>{{SUBSHARE}}</b><span>of my writing was done by subagents</span></div></div>
<div class="res">Swarm stats cover transcripts still on disk, since {{SWARMSINCE}}. Claude Code deletes older ones.</div></div>"""


def render_png(card_path, png_path):
    chromes = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
               "/Applications/Chromium.app/Contents/MacOS/Chromium", shutil.which("google-chrome"),
               shutil.which("chromium"), shutil.which("chromium-browser")]
    for c in chromes:
        if c and os.path.exists(c):
            try:
                subprocess.run([c, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--screenshot={png_path}",
                                "--window-size=1200,675", "--virtual-time-budget=4000", f"file://{card_path}"],
                               capture_output=True, timeout=60)
                return png_path.exists()
            except Exception:
                return False
    return False


def main():
    ap = argparse.ArgumentParser(description="Your year in Claude Code.")
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--out", default=str(HOME / "claude-wrapped"))
    ap.add_argument("--demo", action="store_true", help="use made-up numbers")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--json", action="store_true", help="print raw stats as JSON")
    ap.add_argument("--private", action="store_true", help="hide project names and your prompts")
    ap.add_argument("--plan", type=float, default=0, help="your monthly plan price in $, e.g. 200")
    a = ap.parse_args()
    S = demo(a.year) if a.demo else compute(a.year)
    S["plan"] = a.plan
    if a.private:
        alias = {}
        def hide(n): return alias.setdefault(n, f"project-{len(alias) + 1}")
        S["projects"] = [(hide(n), c) for n, c in S.get("projects", [])]
        for c in S.get("cards", []): c["name"] = hide(c["name"])
        for g in S.get("graveyard", []): g["name"] = hide(g["name"])
        S["unhinged"] = ""
    if a.json:
        print(json.dumps(S, indent=2, default=str)); return
    page, card, tweet = build(S)
    cost_short = f"${S['cost']/1000:,.1f}K".replace(".0K", "K") if S["cost"] >= 1000 else f"${S['cost']:,.0f}"
    page = page.replace("{{YEAR_NEXT}}", str(S["year"] + 1))
    card = card.replace("{{COST_SHORT}}", cost_short)
    out = Path(a.out).expanduser(); out.mkdir(parents=True, exist_ok=True)
    pf, cf, png = out / f"wrapped-{S['year']}.html", out / f"card-{S['year']}.html", out / f"card-{S['year']}.png"
    pf.write_text(page); cf.write_text(card)
    ok = render_png(cf.resolve(), png.resolve())
    print(f"Wrapped page: {pf}")
    print(f"Share card:   {png if ok else cf}")
    print("\nTweet:\n" + tweet)
    if not a.no_open:
        webbrowser.open(pf.resolve().as_uri())


if __name__ == "__main__":
    main()
