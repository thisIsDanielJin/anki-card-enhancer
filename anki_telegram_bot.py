"""
Anki Telegram Bot — Quick Korean Vocab Capture
───────────────────────────────────────────────
Send a Korean word (or comma-separated list) to the Telegram bot
→ auto-translated → Anki card created via AnkiConnect.

If Anki is closed, words queue to pending_cards.json and auto-flush
when Anki comes back (checked every 5 min + on each new message).

REQUIREMENTS:
    pip install python-telegram-bot deep-translator requests

SETUP:
    1. @BotFather → /newbot → get token
    2. @userinfobot → get your numeric chat ID
    3. Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env
    4. Run: python3 anki_telegram_bot.py
"""

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path

from deep_translator import GoogleTranslator
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from anki_common import (
    anki_request, is_anki_running,
    DEFAULT_DECK, NOTE_MODEL,
)

# ── CONFIG ───────────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = int(os.environ.get("TELEGRAM_CHAT_ID", "0"))
DECK_NAME = DEFAULT_DECK
PENDING_FILE = Path(__file__).parent / "pending_cards.json"
FLUSH_INTERVAL_SEC = 300  # 5 minutes

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)

# Track last added notes for /undo (maps chat_id -> list of note_ids)
_last_added_notes = {}


# ── AnkiConnect helpers ──────────────────────────────────────────────────────

def check_duplicate(word):
    """Return True if a note with this Front field already exists in the deck."""
    query = f'deck:"{DECK_NAME}" front:"{word}"'
    notes = anki_request("findNotes", query=query)
    return len(notes) > 0


def add_note(front, back):
    """Add a Basic (and reversed card) note to the deck. Returns the note ID."""
    note_id = anki_request(
        "addNote",
        note={
            "deckName": DECK_NAME,
            "modelName": NOTE_MODEL,
            "fields": {"Front": front, "Back": back, "Extra": ""},
            "tags": ["telegram::new"],
            "options": {"allowDuplicate": False},
        },
    )
    return note_id


# ── Translation ──────────────────────────────────────────────────────────────

_translator = GoogleTranslator(source="ko", target="en")


def translate_korean(text):
    return _translator.translate(text.strip())


# ── Etymology helper ─────────────────────────────────────────────────────────

def _get_etymology_text(korean_word, meaning):
    """Try to get etymology breakdown as plain text. Returns str or None."""
    try:
        from anki_etymology_adder import get_etymology
        has_breakdown, etymology_html = get_etymology(korean_word, meaning)
        if not has_breakdown or not etymology_html:
            return None
        # Strip HTML tags for Telegram plain text
        plain = re.sub(r"<[^>]+>", "", etymology_html).strip()
        return plain
    except Exception:
        return None


# ── Input parsing ────────────────────────────────────────────────────────────

def parse_input(text):
    """Split on commas or newlines, strip whitespace, drop empties."""
    parts = re.split(r"[,\n]+", text)
    return [p.strip() for p in parts if p.strip()]


# ── Pending-card queue ───────────────────────────────────────────────────────

def load_pending():
    if PENDING_FILE.exists():
        try:
            return json.loads(PENDING_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
    return []


def save_pending(cards):
    tmp = PENDING_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PENDING_FILE)


def enqueue_card(front, back):
    cards = load_pending()
    cards.append({
        "front": front,
        "back": back,
        "timestamp": datetime.now().isoformat(),
    })
    save_pending(cards)
    return len(cards)


def flush_pending():
    """Try to add all pending cards to Anki. Returns (flushed, failed, remaining)."""
    cards = load_pending()
    if not cards:
        return 0, 0, 0

    if not is_anki_running():
        return 0, 0, len(cards)

    flushed = 0
    failed = 0
    still_pending = []

    for card in cards:
        try:
            if check_duplicate(card["front"]):
                log.info("Flush skip duplicate: %s", card["front"])
                flushed += 1  # count as handled
                continue
            add_note(card["front"], card["back"])
            log.info("Flushed: %s → %s", card["front"], card["back"])
            flushed += 1
        except Exception as e:
            log.error("Flush failed for %s: %s", card["front"], e)
            still_pending.append(card)
            failed += 1

    save_pending(still_pending)
    return flushed, failed, len(still_pending)


# ── Auth guard ───────────────────────────────────────────────────────────────

def authorized(update: Update) -> bool:
    return update.effective_chat.id == TELEGRAM_CHAT_ID


# ── Telegram handlers ───────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    await update.message.reply_text(
        "Korean → Anki bot ready.\n\n"
        "Send a Korean word (or comma-separated list) and I'll create Anki cards.\n\n"
        "Commands:\n"
        "/status — Anki online/offline + queue count\n"
        "/stats — deck card count + pending enhancements\n"
        "/pending — list queued words\n"
        "/flush — manually flush queue to Anki\n"
        "/undo — delete the last added card(s)"
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    online = is_anki_running()
    pending = load_pending()
    status = "online" if online else "offline"
    await update.message.reply_text(
        f"Anki: {status}\nPending cards: {len(pending)}"
    )


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show deck card count and pending enhancement count."""
    if not authorized(update):
        return

    if not is_anki_running():
        await update.message.reply_text("Anki is offline — can't fetch stats.")
        return

    try:
        # Total cards in deck
        all_cards = anki_request("findCards", query=f'deck:"{DECK_NAME}"')
        total = len(all_cards)

        # Cards with telegram::new tag (pending enhancement)
        new_cards = anki_request("findNotes", query=f'deck:"{DECK_NAME}" tag:telegram::new')
        pending_enhancement = len(new_cards)

        # Pending queue (offline cards)
        pending_queue = len(load_pending())

        msg = (
            f"Deck: {DECK_NAME}\n"
            f"Total cards: {total}\n"
            f"Awaiting enhancement: {pending_enhancement}\n"
            f"Offline queue: {pending_queue}"
        )
        await update.message.reply_text(msg)
    except Exception as e:
        await update.message.reply_text(f"Error fetching stats: {e}")


async def cmd_pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    cards = load_pending()
    if not cards:
        await update.message.reply_text("No pending cards.")
        return
    lines = [f"• {c['front']} → {c['back']}" for c in cards]
    await update.message.reply_text(
        f"Pending ({len(cards)}):\n" + "\n".join(lines)
    )


async def cmd_flush(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return
    flushed, failed, remaining = flush_pending()
    if flushed == 0 and remaining == 0:
        await update.message.reply_text("Nothing to flush.")
    elif remaining > 0 and flushed == 0:
        await update.message.reply_text(
            f"Anki offline — {remaining} cards still queued."
        )
    else:
        msg = f"Flushed {flushed} card(s)."
        if remaining > 0:
            msg += f" {remaining} failed (still queued)."
        await update.message.reply_text(msg)


async def cmd_undo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Delete the most recently added card(s)."""
    if not authorized(update):
        return

    chat_id = update.effective_chat.id
    note_ids = _last_added_notes.get(chat_id, [])
    if not note_ids:
        await update.message.reply_text("Nothing to undo.")
        return

    if not is_anki_running():
        await update.message.reply_text("Anki is offline — can't undo.")
        return

    try:
        anki_request("deleteNotes", notes=note_ids)
        count = len(note_ids)
        _last_added_notes[chat_id] = []
        await update.message.reply_text(f"Deleted {count} card(s).")
        log.info("Undo: deleted %d note(s): %s", count, note_ids)
    except Exception as e:
        await update.message.reply_text(f"Undo failed: {e}")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not authorized(update):
        return

    # Try to flush pending cards opportunistically
    if is_anki_running():
        flushed, _, _ = flush_pending()
        if flushed > 0:
            await update.message.reply_text(f"Flushed {flushed} pending card(s).")

    words = parse_input(update.message.text)
    if not words:
        return

    chat_id = update.effective_chat.id
    added_note_ids = []
    replies = []
    for word in words:
        try:
            translation = translate_korean(word)
        except Exception as e:
            replies.append(f"Translation failed for {word}: {e}")
            log.error("Translation failed: %s — %s", word, e)
            continue

        if is_anki_running():
            try:
                if check_duplicate(word):
                    replies.append(f"Duplicate: {word} (already exists)")
                    continue
                note_id = add_note(word, translation)
                added_note_ids.append(note_id)

                # Try to include etymology breakdown
                line = f"Added: {word} → {translation}"
                etymology = _get_etymology_text(word, translation)
                if etymology:
                    line += f"\n  ({etymology})"

                replies.append(line)
                log.info("Added: %s → %s", word, translation)
            except Exception as e:
                replies.append(f"Error adding {word}: {e}")
                log.error("AnkiConnect error: %s — %s", word, e)
        else:
            count = enqueue_card(word, translation)
            replies.append(
                f"Anki offline — queued: {word} → {translation} ({count} pending)"
            )
            log.info("Queued: %s → %s", word, translation)

    # Track added notes for /undo
    if added_note_ids:
        _last_added_notes[chat_id] = added_note_ids

    await update.message.reply_text("\n".join(replies))


# ── Background flush job ─────────────────────────────────────────────────────

async def flush_job(context: ContextTypes.DEFAULT_TYPE):
    """Called by JobQueue every FLUSH_INTERVAL_SEC."""
    flushed, _, remaining = flush_pending()
    if flushed > 0:
        await context.bot.send_message(
            chat_id=TELEGRAM_CHAT_ID,
            text=f"Flushed {flushed} pending card(s)."
            + (f" {remaining} still queued." if remaining else ""),
        )


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    if not TELEGRAM_BOT_TOKEN:
        log.error("TELEGRAM_BOT_TOKEN not set in .env")
        return
    if not TELEGRAM_CHAT_ID:
        log.error("TELEGRAM_CHAT_ID not set in .env")
        return

    log.info("Starting Anki Telegram bot...")
    log.info("Deck: %s", DECK_NAME)
    log.info("Anki: %s", "online" if is_anki_running() else "offline")
    log.info("Pending cards: %d", len(load_pending()))

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("pending", cmd_pending))
    app.add_handler(CommandHandler("flush", cmd_flush))
    app.add_handler(CommandHandler("undo", cmd_undo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    app.job_queue.run_repeating(flush_job, interval=FLUSH_INTERVAL_SEC, first=60)

    log.info("Bot polling started.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
