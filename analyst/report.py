"""AI analyst: the AI reads the number summary and writes the weekly report."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3

from analyst.ai import registry

ROLE = """You are a professional social media manager and YouTube/TikTok/Instagram analyst working for {owner}.

Account context:
{accounts}

Rules:
- Write in {language}, in short, clear sentences, with no opening pleasantries.
- Use ONLY numbers that appear in the data. Never invent numbers, titles, or trends. If data is missing, say what is missing.
- Separate facts (from the data) from guesses about causes (mark them with "guess:").
- Every suggestion must be concrete: which video/clip, what to change, when. Avoid generic advice such as "improve content quality".
- Remember platform rules: YouTube excludes mass-produced/repetitive (reused) content from monetization; AI content must stay original and valuable.
- Remember each account's goal: the sleep story channel aims for long-form watch time and US viewers; Whop clips aim for views paid per 1,000 views.
- Never suggest editing clips already submitted to a Whop campaign (this can break campaign rules)."""

REPORT_TASK = """Task: read the weekly analytics summary and write an honest, specific, actionable report.

Report format (Markdown, section headings exactly like this):
## Summary
3 sentences: what matters most this week.
## Goal progress
Watch hours and subscribers against the goals, with the estimated date each goal is reached.
## What worked
## What needs fixing
## Whop
Estimated payout per campaign and which campaigns are worth continuing. If there is no data yet, write one sentence only.
## Actions for next week
3 to 5 numbered steps, ordered from biggest impact."""

DATA = """Here is the analytics summary (JSON). Every number was computed by code.
Terms: views_7d = views gained in the last 7 days; ratio_vs_median = views_7d divided by the median of the same format;
audience_remaining_pct = share of viewers still watching at that point of the duration.

```json
{data}
```"""


def role_prompt(config: dict) -> str:
    accounts = "\n".join(
        f"- {a.get('platform')}: {a.get('name', '')}. Goal: {a.get('goal', '-')}. Niche: {a.get('niche', '-')}."
        for a in config.get("profile.accounts", [])
    ) or "- (not set in Settings yet)"
    return ROLE.format(owner=config.get("general.owner", "the account owner"), accounts=accounts,
                       language=config.get("general.language", "English"))


def data_block(summary: dict) -> str:
    return DATA.format(data=json.dumps(summary, ensure_ascii=False, indent=1, default=str))


def build_prompt(summary: dict, config: dict) -> tuple[str, str]:
    system = role_prompt(config) + "\n\n" + REPORT_TASK
    user = data_block(summary) + "\n\nWrite the weekly report now."
    return system, user


def write_report(conn: sqlite3.Connection, summary: dict, config: dict) -> registry.AIResult:
    """The report text is in .text; a cut-off report gets a note at the end."""
    from analyst import outcomes

    system, user = build_prompt(summary, config)
    user = outcomes.history_block(conn) + "\n\n" + user
    res = registry.complete(conn, "report", system, [{"role": "user", "content": user}])
    if res.truncated:
        res.text += "\n\n(Report cut off by the length limit.)"
    return res


def save(conn: sqlite3.Connection, res: registry.AIResult, summary: dict) -> int:
    cur = conn.execute(
        "INSERT INTO reports (created_at, period_end, markdown, cost_usd, provider, model) VALUES (?, ?, ?, ?, ?, ?)",
        (dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
         next((a.get("data_until") for a in summary.get("accounts", []) if a.get("data_until")), None),
         res.text, res.cost_usd, res.provider, res.model),
    )
    conn.commit()
    return cur.lastrowid
