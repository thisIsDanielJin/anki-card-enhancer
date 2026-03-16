"""
Anki Voice Adder
────────────────
Generates Korean pronunciation audio (MP3) for Anki cards using edge-tts
and attaches them via AnkiConnect.

REQUIREMENTS:
    pip install edge-tts requests

SETUP:
    1. Open Anki (must stay open while script runs)
    2. AnkiConnect add-on must be installed (code: 2055492159)
"""

import asyncio
import base64
import os
import re
import tempfile
import time
import argparse

import edge_tts

from anki_common import (
    anki_request, get_all_notes, check_fully_enhanced,
    VOICE_MARKER,
)

# ── CONFIG ──────────────────────────────────────────────────────────────────
# Available Korean voices
KOREAN_VOICES = {
    "SunHi":  "ko-KR-SunHiNeural",
    "InJoon": "ko-KR-InJoonNeural",
    "Hyunsu": "ko-KR-HyunsuMultilingualNeural",
}
DEFAULT_VOICE = "SunHi"
# ────────────────────────────────────────────────────────────────────────────


def strip_html(text):
    """Remove HTML tags to get plain Korean text."""
    return re.sub(r"<[^>]+>", "", text).strip()


def make_filename(korean_word):
    """Generate safe filename for the audio: korean_{word}.mp3"""
    # Remove any characters that might cause filesystem issues
    safe = re.sub(r'[/\\:*?"<>|]', "", korean_word)
    return f"korean_{safe}.mp3"


async def _generate_tts(text, voice_id, output_path):
    """Async helper: generate TTS audio file."""
    communicate = edge_tts.Communicate(text, voice_id)
    await communicate.save(output_path)


def generate_audio(korean_word, voice_name="SunHi"):
    """
    Generate MP3 pronunciation for a Korean word.
    Returns: bytes of the MP3 file
    """
    voice_id = KOREAN_VOICES.get(voice_name, KOREAN_VOICES[DEFAULT_VOICE])

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        tmp_path = tmp.name

    try:
        asyncio.run(_generate_tts(korean_word, voice_id, tmp_path))
        with open(tmp_path, "rb") as f:
            return f.read()
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def store_audio_in_anki(filename, audio_bytes):
    """Store MP3 in Anki's media collection via AnkiConnect."""
    encoded = base64.b64encode(audio_bytes).decode("utf-8")
    anki_request("storeMediaFile", filename=filename, data=encoded)


def update_card_extra_with_audio(note_id, filename, existing_extra):
    """
    Append [sound:filename.mp3] to the Extra field, preserving existing content.
    """
    sound_tag = f"[sound:{filename}]"

    if existing_extra and existing_extra.strip():
        new_extra = existing_extra.rstrip() + "\n" + sound_tag
    else:
        new_extra = sound_tag

    anki_request("updateNoteFields", note={
        "id": note_id,
        "fields": {
            "Extra": new_extra
        }
    })


def run_voice(deck_name, dry_run=False, voice="SunHi", unenhanced_only=False,
              log_callback=None, stop_flag=None, progress_callback=None):
    """
    Run voice adder on a deck. GUI-friendly entry point.

    Args:
        deck_name: Anki deck name to process
        dry_run: If True, preview without modifying cards
        voice: Korean voice name (SunHi, InJoon, Hyunsu)
        unenhanced_only: If True, only process cards missing voice
        log_callback: callable(str) for output (defaults to print)
        stop_flag: callable() returning True to abort early
        progress_callback: callable(current, total) for progress updates

    Returns:
        dict with keys: added, skipped, failed
    """
    log = log_callback or print
    should_stop = stop_flag or (lambda: False)
    progress = progress_callback or (lambda c, t: None)

    voice_id = KOREAN_VOICES.get(voice, KOREAN_VOICES[DEFAULT_VOICE])

    log("── Anki Voice Adder ──────────────────────────────")
    log(f"Deck: {deck_name}")
    log(f"Dry run: {dry_run}")
    log(f"Voice: {voice} ({voice_id})")
    if unenhanced_only:
        log(f"Filter: unenhanced only")
    log("──────────────────────────────────────────────────\n")

    def has_voice(extra):
        return VOICE_MARKER in extra

    notes = get_all_notes(deck_name, unenhanced_only=unenhanced_only,
                          enhancement_check=has_voice, log=log)
    if not notes:
        log("No notes found. Check your deck name and that Anki is open.")
        return {"added": 0, "skipped": 0, "failed": 0}

    skipped = 0
    added = 0
    failed = 0

    for i, card in enumerate(notes):
        if should_stop():
            log("\n⏹ Stopped by user.")
            break

        progress(i + 1, len(notes))

        fields = card.get("fields", {})
        front = fields.get("Front", {}).get("value", "").strip()
        note_id = card.get("note")

        # Get plain Korean text (strip any HTML)
        korean_word = strip_html(front)
        if not korean_word:
            log(f"[{i+1}/{len(notes)}] SKIP (empty front field)")
            skipped += 1
            continue

        # Skip cards that already have audio in Extra
        extra = fields.get("Extra", {}).get("value", "")
        if VOICE_MARKER in extra:
            log(f"[{i+1}/{len(notes)}] SKIP (already has audio): {korean_word}")
            skipped += 1
            continue

        filename = make_filename(korean_word)
        log(f"[{i+1}/{len(notes)}] {korean_word}")

        if dry_run:
            log(f"  [DRY RUN] would add {filename}")
            added += 1
            continue

        try:
            audio_bytes = generate_audio(korean_word, voice)
            log(f"  ✓ generated {filename} ({len(audio_bytes)} bytes)")

            store_audio_in_anki(filename, audio_bytes)
            update_card_extra_with_audio(note_id, filename, extra)
            log(f"  ✓ added to card")
            added += 1

            # Remove telegram::new tag if card is now fully enhanced
            check_fully_enhanced(note_id, log=log)

            time.sleep(0.1)  # Small delay between TTS requests

        except Exception as e:
            log(f"  ✗ Error: {e}")
            failed += 1

    log("\n── Done ──────────────────────────────────────────")
    log(f"  Added:   {added}")
    log(f"  Skipped: {skipped}")
    log(f"  Failed:  {failed}")
    log("──────────────────────────────────────────────────")

    return {"added": added, "skipped": skipped, "failed": failed}


def main():
    from anki_image_adder import select_deck_interactive
    deck_name = select_deck_interactive()
    if not deck_name:
        print("No deck selected. Exiting.")
        return

    run_voice(deck_name, dry_run=DRY_RUN, voice=VOICE)


DRY_RUN = False
VOICE = DEFAULT_VOICE

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Add Korean pronunciation audio to Anki cards')
    parser.add_argument('--dry-run', action='store_true', help='Preview without modifying cards')
    parser.add_argument('--voice', choices=list(KOREAN_VOICES.keys()), default=DEFAULT_VOICE,
                        help=f'Korean voice to use (default: {DEFAULT_VOICE})')
    args = parser.parse_args()

    if args.dry_run:
        DRY_RUN = True
    VOICE = args.voice

    main()
