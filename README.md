# Garmin AI — your training & recovery coach, running on your own computer

Pull **your own** Garmin data onto your machine and turn it into a personal
coach: a training dashboard, plain-English daily notes, and an AI that reads
your real numbers. It is **local-first and read-only** — your data and secrets
never leave your computer, and nothing is ever written back to Garmin.

> Bring your own AI: use the **Claude, Codex, or Cursor CLI** you already have,
> or plug in an **Anthropic / OpenAI API key**. You choose during setup.

---

## Quick start

```bash
git clone <your-fork-url> Garmin-ai
cd Garmin-ai
./setup.sh
```

`setup.sh` creates a private Python environment, installs dependencies, and
runs a short walkthrough that:

1. **Connects your Garmin account** (read-only — password used once for a login
   token, never stored).
2. **Lets you pick your AI** (Claude / Codex / Cursor CLI, or an API key).
3. Optionally sets up the iMessage coach bot (macOS).

Prerequisites: Python 3.10+ (or [uv](https://astral.sh/uv)), and — if you go
the CLI route — the AI CLI of your choice installed and logged in.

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
