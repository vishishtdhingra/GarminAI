# Garmin AI — your training & recovery coach, running on your own computer

Pull **your own** Garmin data onto your machine and turn it into a personal
coach: a training dashboard, plain-English daily notes, and an AI that reads
your real numbers. It is **local-first and read-only** — your data and secrets
never leave your computer, and nothing is ever written back to Garmin.

> Bring your own AI: use the **Claude, Codex, or Cursor CLI** you already have,
> or plug in an **Anthropic / OpenAI API key**. You choose during setup.

> **Platform note:** the data sync, dashboard, Obsidian vault, and AI coach work
> on **macOS, Windows, and Linux**. The **text-yourself features** (morning brief,
> coach bot, workout/sleep texts) rely on **iMessage and are macOS-only**. Windows
> users: see [Windows users](#windows-users) below.

---

## Quick start

Clone the repo, then **double-click `Setup GarminAI.command`** in Finder — or in
a terminal:

```bash
git clone <your-fork-url> Garmin-ai
cd Garmin-ai
./setup.sh
```

The setup creates a private Python environment, installs dependencies, then opens
the **Configurator** — a local web page (`http://localhost:8766`, served by a tiny
backend on your Mac; nothing leaves the machine) where you do everything in one
place, with a status badge next to each step:

1. **Connect your Garmin account** — opens a Terminal for the one-time login so
   your password is typed hidden and only a token is saved (never your password).
2. **Pick your AI** (Claude / Codex / Cursor CLI, or an Anthropic/OpenAI API key).
3. **iMessage** — your self-handle + the two macOS permissions it needs (below).
4. **Choose the time** your morning brief should arrive.
5. **Download your history** (as far back as you want; runs in the background).
6. **Turn on the background services**, then build your dashboard.

Re-open the Configurator anytime with **`Configure GarminAI.command`**. Prefer a
terminal walkthrough? Run `.venv/bin/python scripts/onboard.py` instead.

Prerequisites: **macOS** (the iMessage parts are Mac-only), Python 3.10+ (or
[uv](https://astral.sh/uv)), and — if you pick a CLI AI — that CLI installed and
logged in.

---

## macOS permissions & iMessage (the one part you must click)

The coach texts **you** on iMessage and reads your replies. macOS guards those
two abilities, and **no script can grant them for you** — you toggle them once:

1. **Full Disk Access** — lets the bot *read* your incoming messages
   (`~/Library/Messages/chat.db`).
   System Settings ▸ Privacy & Security ▸ **Full Disk Access** ▸ `+`, then add your
   project's Python: `.venv/bin/python` (the setup prints the exact path; in the
   file picker press **Cmd+Shift+G** and paste it).
2. **Automation ▸ Messages** — lets the bot *send*. The first time it sends,
   macOS pops up “allow control of Messages” — click **OK**.

**Your iMessage handle:** use your **Apple ID email**. It reaches you on any
device signed into iMessage, even if your phone number or SIM changes (e.g. while
travelling) — a phone number can silently stop delivering.

**On-time morning delivery:** the setup schedules a daily `pmset` wake at your
chosen time (needs your admin password). For the most reliable delivery, keep the
Mac on power overnight. If it's asleep/off, the brief still arrives the first time
you open the laptop that day.

---

## Background services

Setup installs these as per-user launchd agents (`com.garminai.*`):

| service | what it does |
|---|---|
| morning brief | syncs, rebuilds the dashboard, texts your brief, checks the AI |
| iMessage bot | answers “coach me” and questions, always on |
| workout-watch | texts a take on each new workout |
| sleep-watch | texts once last night's sleep syncs |
| dashboard | serves http://localhost:8765 |
| health-check | warns you by text if the AI backend goes unreachable |

Manage them anytime:

```bash
.venv/bin/python scripts/install_services.py     # (re)install + schedule wake
.venv/bin/python scripts/uninstall_services.py   # stop & remove everything
```

---

## Windows users

Everything **except iMessage** works on Windows. You get your data, the
dashboard, the Obsidian vault, and an AI coach you can ask from the terminal —
but **no self-texting** (morning brief / coach bot / workout texts), because
those use Apple's iMessage, which only exists on macOS.

The `Setup GarminAI.command` / `setup.sh` launcher is mac/Linux shell, so on
Windows run these steps once in **PowerShell** from the project folder:

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r scripts\requirements.txt
.venv\Scripts\python scripts\garmin_login.py          # one-time Garmin login
.venv\Scripts\python scripts\garmin_sync.py --days 365 # download history (use a bigger number for more)
.venv\Scripts\python scripts\build_dashboard.py
```

Then day to day:

```powershell
.venv\Scripts\python scripts\dashboard_server.py       # http://localhost:8765
.venv\Scripts\python scripts\ai.py "coach me - hard or easy today?"
```

**Keep it updated automatically** with **Task Scheduler**: create a Basic Task
that runs daily and launches
`...\.venv\Scripts\python.exe` with argument
`...\scripts\garmin_sync.py --days 7`, then a second action for
`...\scripts\build_dashboard.py`. (Reading your watch still needs nothing on
Windows — it's all over the internet to Garmin, read-only.)

> Prefer the full experience? Running the project under **WSL2** behaves like
> Linux (same caveat: no iMessage), and the bash `setup.sh` works there.

---

## Everyday use

```bash
# Pull your latest data (default: last 30 days)
.venv/bin/python scripts/garmin_sync.py --days 30

# Build the dashboard, then open garmin/dashboard.html
.venv/bin/python scripts/build_dashboard.py

# Ask your coach anything from the terminal
.venv/bin/python scripts/ai.py "coach me — hard or easy today?"
```

Change your AI or re-connect Garmin anytime by re-running `./setup.sh`, or edit
`scripts/ai_config.json` directly (see `scripts/ai_config.example.json`).

---

## Choosing your AI (`scripts/ai_config.json`)

| provider        | what it uses                                   |
|-----------------|------------------------------------------------|
| `claude_cli`    | your local `claude` CLI + Claude subscription  |
| `codex_cli`     | your local `codex` CLI                         |
| `cursor_cli`    | your local `cursor-agent` CLI                  |
| `anthropic_api` | Anthropic API, key from `$ANTHROPIC_API_KEY`   |
| `openai_api`    | OpenAI API, key from `$OPENAI_API_KEY`         |

API keys are read from **environment variables only** — they are never written
to any file in this repo, so they cannot be committed. If no AI is reachable,
the coach falls back to a built-in rule-based reply, so it never goes silent.

---

## What it collects

- **Workouts:** type, duration, distance, elevation, heart rate, pace,
  calories, running splits/intervals, and Garmin training-effect numbers.
- **Recovery:** sleep (with stages + naps), HRV, resting heart rate,
  Body Battery, stress, steps, training readiness.

Stored as `garmin/data.json` plus one readable note per day/workout under
`garmin/wellness/` and `garmin/workouts/`.

---

## Optional: browse it in Obsidian

The `garmin/` folder **is** an [Obsidian](https://obsidian.md) vault. Every
sync writes one recovery note per day and one note per workout, each auto-tagged
and cross-linked, so you can explore your training as a connected graph.

1. Install Obsidian (free), then **Open folder as vault** → select the
   `garmin/` folder in this project.
2. See the web of connections: left ribbon → **graph icon** (or ⌘P →
   *"Graph view: Open graph view"*).
3. Filter with tags in search, e.g. `tag:#workout`, `tag:#sleep/poor`,
   `tag:#readiness/rest`.

The daily sync keeps the notes up to date. To rebuild every note on demand
(e.g. after changing the tag/link scheme):

```bash
.venv/bin/python scripts/build_vault.py
```

**Tags:** workouts get `#workout`, `#type/<run|hiit|strength|…>`,
`#duration/…`, `#intensity/…`; recovery days get `#recovery`, `#sleep/…`,
`#hrv/…`, `#rhr/…`, `#readiness/…`. Each workout links to that day's recovery
note, and recovery notes link to the previous/next day — a timeline backbone
for the graph.

---

## Privacy & safety (please read before pushing to git)

Everything personal is **git-ignored** and stays on your machine:

- `.garmin-tokens/` — your Garmin login token
- `garmin/` — all your health data (only `.gitkeep` + `events.example.json` are tracked)
- `scripts/ai_config.json`, `scripts/bot_config.json` — your config (templates: `*.example.json`)
- API keys — read from environment variables, never stored in the repo

**Before your first push, sanity-check that nothing personal is staged:**

```bash
git status --porcelain      # scan the list — no data.json, no tokens, no phone number
git check-ignore garmin/data.json .garmin-tokens scripts/ai_config.json   # should print each path
```

If those files show up as *ignored*, you're safe to commit.

---

## Contributing

Contributors get the same protections: clone, run `./setup.sh`, and your own
Garmin login, data, and AI keys are automatically kept out of git by
`.gitignore`. Never commit anything under `garmin/`, `.garmin-tokens/`, or a
real `*_config.json` — commit changes to the `*.example.json` templates instead.
