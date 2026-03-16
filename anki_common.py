"""
Anki Common — Shared utilities for Anki enhancer scripts
─────────────────────────────────────────────────────────
Consolidates duplicated code: .env loading, AnkiConnect helpers,
note fetching, tagging, and shared constants.
"""

import os
import requests
from pathlib import Path

# ── Load .env from script directory ──────────────────────────────────────────
_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    for line in _env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, val = line.partition("=")
            os.environ.setdefault(key.strip(), val.strip())

# ── Constants ────────────────────────────────────────────────────────────────
ANKI_CONNECT_URL = os.environ.get("ANKI_CONNECT_URL", "http://127.0.0.1:8765")
DEFAULT_DECK = ">--Language--< -------------------------------::VHS Koreanisch"
NOTE_MODEL = "Basic (and reversed card)"

# Enhancement markers — used to detect what's already in the Extra field
ETYMOLOGY_MARKER = '<div class="etymology"'
IMAGE_MARKER = "<img"
VOICE_MARKER = "[sound:"

# Skip tags — applied when Claude decides a card doesn't need enhancement
TAG_NO_ETYMOLOGY = "enhanced::no-etymology"
TAG_NO_IMAGE = "enhanced::no-image"


# ── AnkiConnect helpers ──────────────────────────────────────────────────────

def anki_request(action, **params):
    """Send a request to AnkiConnect and return the result."""
    payload = {"action": action, "version": 6, "params": params}
    response = requests.post(ANKI_CONNECT_URL, json=payload, timeout=5)
    result = response.json()
    if result.get("error"):
        raise Exception(f"AnkiConnect error: {result['error']}")
    return result["result"]


def is_anki_running():
    """Check if Anki is running and AnkiConnect is available."""
    try:
        anki_request("version")
        return True
    except Exception:
        return False


def get_all_decks():
    """Fetch all deck names from Anki, excluding Default."""
    deck_names = anki_request("deckNames")
    return [d for d in deck_names if d and d != "Default"]


def get_all_notes(deck_name, unenhanced_only=False, enhancement_check=None,
                  skip_tag=None, log=print):
    """Fetch unique notes (not cards) to avoid processing reversed duplicates.

    Args:
        deck_name: Anki deck name to query.
        unenhanced_only: If True, filter to only notes missing the target enhancement.
        enhancement_check: callable(extra_str) -> bool, returns True if this
            enhancement is already present. Used with unenhanced_only.
        skip_tag: If provided, exclude notes that have this tag (e.g. "enhanced::no-etymology").
        log: callable(str) for output (defaults to print).
    """
    query = f'deck:"{deck_name}"'
    card_ids = anki_request("findCards", query=query)
    log(f"Found {len(card_ids)} cards in deck.")
    if not card_ids:
        return []

    cards_info = anki_request("cardsInfo", cards=card_ids)

    # Deduplicate by note ID — Basic+Reversed creates 2 cards per note
    seen_notes = {}
    for card in cards_info:
        note_id = card.get("note")
        if note_id not in seen_notes:
            seen_notes[note_id] = card

    unique = list(seen_notes.values())
    log(f"Deduplicated to {len(unique)} unique notes.")

    # Filter out notes with skip_tag (cards Claude already rejected)
    if skip_tag:
        before = len(unique)
        unique = [n for n in unique if skip_tag not in n.get("tags", [])]
        skipped_count = before - len(unique)
        if skipped_count > 0:
            log(f"Skipped {skipped_count} notes tagged '{skip_tag}'.")

    if unenhanced_only and enhancement_check:
        filtered = [n for n in unique
                    if not enhancement_check(n.get("fields", {}).get("Extra", {}).get("value", ""))]
        log(f"Filtered to {len(filtered)} unenhanced notes.\n")
        return filtered

    log("")
    return unique


# ── Tagging helpers ──────────────────────────────────────────────────────────

def remove_tag(note_id, tag):
    """Remove a tag from a note."""
    anki_request("removeTags", notes=[note_id], tags=tag)


def add_tag(note_id, tag):
    """Add a tag to a note."""
    anki_request("addTags", notes=[note_id], tags=tag)


def check_fully_enhanced(note_id, log=print):
    """Check if a note has all three enhancements. If so, remove telegram::new tag.

    Returns True if the tag was removed."""
    note_info = anki_request("notesInfo", notes=[note_id])[0]
    if "telegram::new" not in note_info.get("tags", []):
        return False

    extra = note_info["fields"]["Extra"]["value"]
    if ETYMOLOGY_MARKER in extra and IMAGE_MARKER in extra and VOICE_MARKER in extra:
        remove_tag(note_id, "telegram::new")
        log(f"  ✓ removed telegram::new tag (fully enhanced)")
        return True
    return False
