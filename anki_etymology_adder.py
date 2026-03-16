"""
Anki Etymology Adder
────────────────────
Adds word breakdowns and etymology information to Korean Anki cards.
For compound words (especially Sino-Korean), shows what each component means
to help understand patterns and make memorization easier.

REQUIREMENTS:
    pip install requests anthropic

SETUP:
    1. Open Anki (must stay open while script runs)
    2. AnkiConnect add-on must be installed (code: 2055492159)
    3. Fill in your API keys below
"""

import anthropic
import json
import re
import time
import argparse
import os

from anki_common import (
    anki_request, get_all_notes, remove_tag, add_tag, check_fully_enhanced,
    ETYMOLOGY_MARKER, TAG_NO_ETYMOLOGY, DEFAULT_DECK,
)

# ── CONFIG ──────────────────────────────────────────────────────────────────
DECK_NAME = DEFAULT_DECK

# Set to True for a dry run — Claude analyzes & prints what it would add,
# but won't actually modify cards
DRY_RUN = False

# Set to True to overwrite existing etymology (otherwise skips cards with etymology)
FORCE_UPDATE = False
# ────────────────────────────────────────────────────────────────────────────

claude = anthropic.Anthropic(
    api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
    base_url=os.environ.get("ANTHROPIC_BASE_URL", "http://localhost:6655/anthropic/"),
)


def get_etymology(korean_word, meaning):
    """
    Ask Claude to analyze the Korean word and provide etymology/breakdown.
    Returns: (has_breakdown: bool, etymology_html: str)
    """
    prompt = f"""You are a Korean language expert helping students understand word structure and patterns.

Korean word: {korean_word}
Meaning: {meaning}

Analyze this word and provide a breakdown using KOREAN SYLLABLES ONLY (Hangul), NOT Chinese characters.

**When to provide breakdown:**
- ✓ Compound words where each Korean syllable has its own meaning
  Example: 세수 → 세 (wash) + 수 (water)
  Example: 학교 → 학 (study/learn) + 교 (teach/school)
  Example: 생일 → 생 (life/birth) + 일 (day)
- ✓ Native Korean compounds with clear parts
  Example: 손가락 → 손 (hand) + 가락 (long thing/stick)
- ✓ Words where recognizing the syllables helps learn patterns
  Example: 교실 → 교 (teaching) + 실 (room)

**When NOT to provide breakdown:**
- ✗ Single-syllable words (책, 집, etc.)
- ✗ Loanwords (컴퓨터, 버스, etc.)
- ✗ Words where syllables have no individual meaning
- ✗ Pure native words that don't break down meaningfully

**CRITICAL:** Use ONLY Korean syllables (Hangul). Do NOT show Chinese characters (Hanja).

Format: Show each Korean syllable with its meaning in parentheses.

Respond in JSON:
{{
    "has_breakdown": true/false,
    "etymology": "HTML formatted breakdown using only Hangul, or null if no breakdown"
}}

Example response for 세수:
{{
    "has_breakdown": true,
    "etymology": "<span style='color:#666;font-size:0.9em;'>세 (wash) + 수 (water)</span>"
}}

Example response for 학교:
{{
    "has_breakdown": true,
    "etymology": "<span style='color:#666;font-size:0.9em;'>학 (study) + 교 (teach)</span>"
}}

Example response for 책 (single syllable):
{{
    "has_breakdown": false,
    "etymology": null
}}

Example response for 컴퓨터 (loanword):
{{
    "has_breakdown": false,
    "etymology": null
}}"""

    message = claude.messages.create(
        model="anthropic--claude-4.5-sonnet",
        max_tokens=300,
        messages=[{"role": "user", "content": prompt}]
    )

    raw = message.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    data = json.loads(raw.strip())
    return data.get("has_breakdown", False), data.get("etymology")


def update_card_with_etymology(note_id, etymology_html, existing_extra):
    """
    Update the Extra field with etymology above any existing content.
    Preserves existing images.
    """
    # Build new Extra field content
    etymology_section = f'<div class="etymology" style="margin-bottom:8px;">{etymology_html}</div>'

    # If there's existing content (like images), keep it below
    if existing_extra and existing_extra.strip():
        new_extra = etymology_section + "\n" + existing_extra
    else:
        new_extra = etymology_section

    anki_request("updateNoteFields", note={
        "id": note_id,
        "fields": {
            "Extra": new_extra
        }
    })


def run_etymology(deck_name, dry_run=False, force_update=False, unenhanced_only=False,
                  log_callback=None, stop_flag=None, progress_callback=None):
    """
    Run etymology adder on a deck. GUI-friendly entry point.

    Args:
        deck_name: Anki deck name to process
        dry_run: If True, preview without modifying cards
        force_update: If True, overwrite existing etymology
        unenhanced_only: If True, only process cards missing etymology
        log_callback: callable(str) for output (defaults to print)
        stop_flag: callable() returning True to abort early
        progress_callback: callable(current, total) for progress updates

    Returns:
        dict with keys: added, no_breakdown, skipped, failed
    """
    log = log_callback or print
    should_stop = stop_flag or (lambda: False)
    progress = progress_callback or (lambda c, t: None)

    log("── Anki Etymology Adder ──────────────────────────")
    log(f"Deck: {deck_name}")
    log(f"Dry run: {dry_run}")
    log(f"Force update: {force_update}")
    if unenhanced_only:
        log(f"Filter: unenhanced only")
    log("──────────────────────────────────────────────────\n")

    def has_etymology(extra):
        return ETYMOLOGY_MARKER in extra

    skip_tag = TAG_NO_ETYMOLOGY if unenhanced_only else None
    notes = get_all_notes(deck_name, unenhanced_only=unenhanced_only,
                          enhancement_check=has_etymology, skip_tag=skip_tag, log=log)
    if not notes:
        log("No notes found. Check your deck name and that Anki is open.")
        return {"added": 0, "no_breakdown": 0, "skipped": 0, "failed": 0}

    skipped = 0
    added = 0
    no_breakdown = 0
    failed = 0

    for i, card in enumerate(notes):
        if should_stop():
            log("\n⏹ Stopped by user.")
            break

        progress(i + 1, len(notes))

        fields = card.get("fields", {})
        front = fields.get("Front", {}).get("value", "").strip()
        back  = fields.get("Back",  {}).get("value", "").strip()
        note_id = card.get("note")

        extra = fields.get("Extra", {}).get("value", "")

        # Skip cards that already have etymology (unless force update)
        if not force_update and ETYMOLOGY_MARKER in extra:
            log(f"[{i+1}/{len(notes)}] SKIP (already has etymology): {front}")
            skipped += 1
            continue

        log(f"[{i+1}/{len(notes)}] {front} → {back}")

        try:
            has_breakdown, etymology_html = get_etymology(front, back)

            if not has_breakdown or not etymology_html:
                log(f"  ○ no breakdown needed")
                no_breakdown += 1
                # Tag so we don't re-evaluate next time
                if not dry_run:
                    add_tag(note_id, TAG_NO_ETYMOLOGY)
                continue

            log(f"  ✓ etymology: {etymology_html[:60]}...")

            if dry_run:
                log(f"  [DRY RUN] would add etymology")
                added += 1
                continue

            # Remove old etymology if force updating
            if force_update and ETYMOLOGY_MARKER in extra:
                extra = re.sub(r'<div class="etymology"[^>]*>.*?</div>\s*', '', extra, count=1, flags=re.DOTALL).strip()

            update_card_with_etymology(note_id, etymology_html, extra)
            log(f"  ✓ updated Extra field")
            added += 1

            # Remove telegram::new tag if card is now fully enhanced
            check_fully_enhanced(note_id, log=log)

            time.sleep(0.2)  # Small delay to be nice to the API

        except Exception as e:
            log(f"  ✗ Error: {e}")
            failed += 1

    log("\n── Done ──────────────────────────────────────────")
    log(f"  Added:        {added}")
    log(f"  No breakdown: {no_breakdown}")
    log(f"  Skipped:      {skipped}")
    log(f"  Failed:       {failed}")
    log("──────────────────────────────────────────────────")

    return {"added": added, "no_breakdown": no_breakdown, "skipped": skipped, "failed": failed}


def main():
    run_etymology(DECK_NAME, dry_run=DRY_RUN, force_update=FORCE_UPDATE)


if __name__ == "__main__":
    # Parse command-line arguments
    parser = argparse.ArgumentParser(description='Add etymology breakdowns to Anki cards')
    parser.add_argument('--dry-run', action='store_true', help='Preview without modifying cards')
    parser.add_argument('--force', action='store_true', help='Update cards that already have etymology')
    args = parser.parse_args()

    # Override config with command-line args
    if args.dry_run:
        DRY_RUN = True
    if args.force:
        FORCE_UPDATE = True

    main()
