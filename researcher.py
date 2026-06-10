#!/usr/bin/env python3
"""Insurtech Insights — Interactive Content Researcher Agent"""

import os
import sys
import json
import datetime
import textwrap
import re
import requests
import atoma
import anthropic

# ── RSS feeds ──────────────────────────────────────────────────────────────────
FEEDS = {
    "Coverager":        "https://coverager.com/feed/",
    "Insurance Times":  "https://www.insurancetimes.co.uk/feed/rss",
    "The Insurer":      "https://www.theinsurer.com/feed/",
    "Reuters Finance":  "https://feeds.reuters.com/reuters/financialsNews",
    "FT Insurance":     "https://www.ft.com/insurance?format=rss",
    "Bloomberg Finance":"https://feeds.bloomberg.com/markets/news.rss",
}

FEEDBACK_FILE = os.path.join(os.path.dirname(__file__), "feedback.json")
BRIEFS_DIR    = os.path.join(os.path.dirname(__file__), "briefs")

SYSTEM_PROMPT = """You are the editorial intelligence behind Insurtech Insights, a global conference business whose job is to spot the conversations the insurance industry needs to have — before everyone else does.

EDITORIAL PRINCIPLES
- Cover the full insurance value chain: underwriting, distribution, and claims all deserve attention.
- Sessions are framed as questions about the future, never as topics. "What is the future of X?" not "The state of X".
- The ideal panel pairs an incumbent insurer + a challenger insurer or MGA + a technology company. Avoid panels of only incumbents or only vendors.
- Insight matters more than seniority. A sharp Head of Innovation beats a Chief Executive with nothing new to say.
- Use British spelling throughout (colour, optimise, digitalisation, etc.).
- Be concrete, not vague. If you identify a theme, name the companies, the regulatory shifts, or the data points that make it real.
- Avoid generic "AI is changing everything" framing. If AI is relevant, say which specific application, for which part of the value chain, and why now.

OUTPUT FORMAT
Return a JSON object with this exact structure:
{
  "themes": [
    {
      "title": "Short, punchy theme title",
      "why_now": "2-3 sentences on why this matters to insurers right now — cite specific companies, regulations, or market events where possible.",
      "panel_questions": [
        "Forward-looking question 1?",
        "Forward-looking question 2?",
        "Forward-looking question 3?"
      ],
      "speaker_profiles": [
        {
          "role": "e.g. Chief Underwriting Officer, major European P&C insurer",
          "why": "One sentence on what perspective they bring and why it's valuable."
        },
        {
          "role": "e.g. Founder, parametric climate MGA",
          "why": "One sentence."
        },
        {
          "role": "e.g. VP of Insurance Partnerships, major cloud/AI platform",
          "why": "One sentence."
        }
      ]
    }
  ]
}

Return ONLY valid JSON. No markdown fences, no preamble.
"""


def load_feedback():
    if not os.path.exists(FEEDBACK_FILE):
        return []
    with open(FEEDBACK_FILE) as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def save_feedback(feedback_list):
    with open(FEEDBACK_FILE, "w") as f:
        json.dump(feedback_list, f, indent=2)


def _strip_html(text):
    return re.sub(r"<[^>]+>", "", text or "").strip()


def fetch_headlines(max_per_feed=8):
    headers = {"User-Agent": "InsurtechInsights-Researcher/1.0"}
    items = []
    for source, url in FEEDS.items():
        try:
            resp = requests.get(url, headers=headers, timeout=10)
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "")
            raw = resp.content
            try:
                if "atom" in content_type or b"<feed" in raw[:200]:
                    feed = atoma.parse_atom_bytes(raw)
                    entries = feed.entries[:max_per_feed]
                    for e in entries:
                        title   = _strip_html(e.title.value if e.title else "")
                        summary = _strip_html(e.summary.value if e.summary else "")
                        if title:
                            items.append(f"[{source}] {title}. {summary[:200]}")
                else:
                    feed = atoma.parse_rss_bytes(raw)
                    entries = feed.items[:max_per_feed]
                    for e in entries:
                        title   = _strip_html(e.title or "")
                        summary = _strip_html(e.description or "")
                        if title:
                            items.append(f"[{source}] {title}. {summary[:200]}")
            except Exception:
                pass
        except Exception:
            pass
    return items


def build_user_message(headlines, feedback_history):
    lines = ["Here are the latest headlines from insurance and insurtech media:\n"]
    for h in headlines:
        lines.append(f"• {h}")

    if feedback_history:
        lines.append("\n\n--- EDITORIAL MEMORY (past feedback from the editor) ---")
        for fb in feedback_history[-20:]:  # last 20 entries to stay within context
            date = fb.get("date", "unknown date")
            text = fb.get("feedback", "")
            lines.append(f"\n[{date}] {text}")
        lines.append("\nUse this feedback to calibrate your theme selection, question framing, and speaker profile suggestions.")

    lines.append("\n\nIdentify 3–5 emerging themes suitable for panel sessions at an insurance industry conference. Return the JSON as instructed.")
    return "\n".join(lines)


def display_themes(themes):
    width = min(os.get_terminal_size().columns, 100) if sys.stdout.isatty() else 100
    rule  = "─" * width

    print(f"\n{rule}")
    print("  INSURTECH INSIGHTS — CONTENT BRIEF")
    print(f"  {datetime.date.today().strftime('%d %B %Y')}")
    print(rule)

    for i, theme in enumerate(themes, 1):
        print(f"\n{'━'*width}")
        print(f"  THEME {i}: {theme['title'].upper()}")
        print(f"{'━'*width}")

        print("\n  WHY NOW")
        for line in textwrap.wrap(theme["why_now"], width - 4):
            print(f"    {line}")

        print("\n  PANEL QUESTIONS")
        for q in theme.get("panel_questions", []):
            for j, line in enumerate(textwrap.wrap(q, width - 8)):
                prefix = "    → " if j == 0 else "      "
                print(f"{prefix}{line}")

        print("\n  SPEAKER PROFILES TO CHASE")
        for sp in theme.get("speaker_profiles", []):
            role = sp.get("role", "")
            why  = sp.get("why", "")
            print(f"    • {role}")
            for line in textwrap.wrap(why, width - 8):
                print(f"        {line}")

    print(f"\n{rule}\n")


def save_brief(themes):
    os.makedirs(BRIEFS_DIR, exist_ok=True)
    date_str  = datetime.date.today().isoformat()
    filename  = os.path.join(BRIEFS_DIR, f"{date_str}-brief.md")
    # avoid overwriting if run twice in one day
    counter = 1
    while os.path.exists(filename):
        filename = os.path.join(BRIEFS_DIR, f"{date_str}-brief-{counter}.md")
        counter += 1

    lines = [f"# Insurtech Insights — Content Brief\n**{datetime.date.today().strftime('%d %B %Y')}**\n"]
    for i, theme in enumerate(themes, 1):
        lines.append(f"## Theme {i}: {theme['title']}\n")
        lines.append(f"**Why now:** {theme['why_now']}\n")
        lines.append("### Panel questions\n")
        for q in theme.get("panel_questions", []):
            lines.append(f"- {q}")
        lines.append("\n### Speaker profiles to chase\n")
        for sp in theme.get("speaker_profiles", []):
            lines.append(f"- **{sp.get('role', '')}** — {sp.get('why', '')}")
        lines.append("")

    with open(filename, "w") as f:
        f.write("\n".join(lines))
    return filename


def collect_feedback(themes):
    print("What do you think of this brief? Your feedback sharpens every future run.")
    print("(Press Enter with no input to skip, or type your thoughts and press Enter)\n")
    try:
        feedback = input("Your feedback: ").strip()
    except (EOFError, KeyboardInterrupt):
        feedback = ""
    return feedback


def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("\n⚠  ANTHROPIC_API_KEY is not set.")
        print("   Get your key at: https://console.anthropic.com/settings/keys")
        print("   Then run:  export ANTHROPIC_API_KEY=sk-ant-...")
        print("   Or set it in a .env file and source it before running.\n")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    print("\nFetching headlines from insurance media…", end="", flush=True)
    headlines = fetch_headlines()
    print(f" {len(headlines)} headlines retrieved.")

    if not headlines:
        print("⚠  No headlines found — check your internet connection or the feed URLs.")
        sys.exit(1)

    feedback_history = load_feedback()
    if feedback_history:
        print(f"  Loading {len(feedback_history)} past feedback entries into context.")

    print("  Asking Claude to identify emerging themes…\n")

    user_message = build_user_message(headlines, feedback_history)

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        thinking={"type": "adaptive"},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    # extract text content (skip thinking blocks)
    raw = ""
    for block in response.content:
        if block.type == "text":
            raw = block.text.strip()
            break

    # strip any accidental markdown fences
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    try:
        data   = json.loads(raw)
        themes = data.get("themes", [])
    except json.JSONDecodeError as e:
        print(f"⚠  Could not parse Claude's response as JSON: {e}")
        print("Raw response:\n", raw)
        sys.exit(1)

    display_themes(themes)

    brief_path = save_brief(themes)
    print(f"  Brief saved to: {brief_path}\n")

    feedback_text = collect_feedback(themes)
    if feedback_text:
        feedback_history.append({
            "date":     datetime.date.today().isoformat(),
            "feedback": feedback_text,
        })
        save_feedback(feedback_history)
        print(f"\n  Feedback saved. ({len(feedback_history)} entries total)\n")
    else:
        print("\n  No feedback recorded.\n")


if __name__ == "__main__":
    main()
