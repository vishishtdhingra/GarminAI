# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Existing codebase, not greenfield. Python 3.12 (via `uv`, in `.venv/`) for all data
work; `python-garminconnect` for the read-only Garmin pull. The visual surface is a
**self-contained HTML file** (`garmin/dashboard.html`) with inline SVG and inline
CSS — no build step, no framework, no external assets — served locally by a small
Python server (`scripts/dashboard_server.py`, localhost:8765) that also handles the
in-page ↻ Update and Events actions. The AI "brain" is the Claude CLI run headless.
Any future visual work must keep the dashboard a single portable HTML file that opens
on its own.

## Users

Primary (and today only) user: Vishisht — a runner/endurance athlete based in New
Delhi, training toward races. Non-technical: he does not read or write code, uses the
tools through plain-English notes, an iMessage bot, and the dashboard. He wants results
one clear step at a time and good defaults over long questionnaires.

Secondary, possible-future audience: a coach or family member who might be given
**read-only** visibility later. Design should not hard-code a single-viewer assumption
that would be painful to loosen, but nothing is shared today.

## Product Purpose

Pull Vishisht's *own* Garmin training and recovery data onto his Mac and turn it into
tools that help him train smart and recover well: a coach that says go hard / easy /
rest today, a dashboard that shows the whole picture at a glance, and deep history for
when he wants to analyze. Success = he trusts the numbers, glances and knows what to do,
and stops over-training against his own recovery signals.

## Positioning

Not another cloud fitness app. This is a **private, local-first, read-only** layer over
his real Garmin data, where an AI coach reasons over *his* actual sleep, HRV, resting
HR, Body Battery, training load, readiness, and workout splits — never generic advice.
The data is the source of truth and it lives only on his machine.

## Operating Context

- Daily rhythm: an automatic morning sync (~7:28am, via a scheduled wake) pulls the
  latest days, rebuilds the dashboard, and texts a detailed morning brief over iMessage.
- Surfaces in use: the **dashboard** (opened at http://localhost:8765 so its buttons
  work), the **iMessage bot** (self-thread, "coach me" and ad-hoc questions), the
  **coach skill**, workout-take texts after new activities, sleep-synced-late texts, and
  an **Obsidian vault** of linked daily/workout notes.
- Data model: `garmin/data.json` is the source of truth; per-day wellness notes and
  per-workout notes (with splits) are generated from it and merged, never clobbered.
- Events: local `garmin/events.json` drives a race countdown across coach, bot, and brief.

## Capabilities and Constraints

- Collects: workouts (type, duration, distance, elevation, HR, pace, splits/laps,
  training-effect, load) and recovery (sleep with stages + bed/wake times, HRV, resting
  HR, Body Battery, stress, steps, training readiness).
- Read-only to Garmin; the sync merges with existing history and never deletes it.
- Fully local: no cloud, no LAN/internet exposure (the user declined that on 2026-09-12);
  the local server holds no power assertion and never keeps the Mac awake.
- Terminology to keep consistent: the coach's daily read is **Rest / Easy / Moderate /
  Hard**; recovery framing centers on readiness, sleep, and HRV trends.
- "Sleep" in the brief/messages means **last night only**, never an older fallback.

## Brand Commitments

No formal brand. Voice is plain-English, calm, non-technical, and honest about the data
(it shows genuinely low readiness as-is rather than sugar-coating). Name in use:
"Garmin AI". No logo or identity assets exist yet — future work must not invent brand
claims or fabricate an identity.

## Evidence on Hand

Real personal data only: ~102 wellness days + ~89 workouts backfilled from mid-April
2026 onward, in `garmin/data.json`, growing daily. A shipped, working dashboard
(`garmin/dashboard.html`) is the incumbent visual surface. No testimonials, customers,
benchmarks, pricing, or third-party proof exist — none should ever be fabricated.

## Product Principles

1. **His numbers, never generic advice** — every verdict traces to his real data.
2. **Local and private by default** — data stays on the Mac; sharing is opt-in and
   read-only, never assumed.
3. **Read-only and non-destructive** — never write to Garmin; never clobber history.
4. **Glanceable first, deep on demand** — the key call (rest/easy/moderate/hard) and
   core numbers read in seconds; full history and splits are one step away.
5. **Plain-English, done for him** — nothing should require code or terminal knowledge
   to use day to day.

## Accessibility & Inclusion

No formal standard established. Practical requirement: the dashboard must stay fast to
glance at and legible in both light and dark, with numbers large and high-contrast
enough to read at a glance.
