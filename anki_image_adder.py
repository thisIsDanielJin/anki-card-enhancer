"""
Anki Image Adder
────────────────
Reads cards from your Anki deck, uses Claude to decide if a word
suits an image, fetches one from Unsplash, and saves it to the
"Extra" field of each card via AnkiConnect.

REQUIREMENTS:
    pip install requests anthropic

SETUP:
    1. Open Anki (must stay open while script runs)
    2. AnkiConnect add-on must be installed (code: 2055492159)
    3. Fill in your API keys below
"""

import requests
import anthropic
import base64
import json
import time
import argparse
import os
from pathlib import Path

# ── Load .env from script directory ──────────────────────────────────────────
_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    for line in _env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, val = line.partition("=")
            os.environ.setdefault(key.strip(), val.strip())

# ── CONFIG ──────────────────────────────────────────────────────────────────
UNSPLASH_ACCESS_KEY = os.environ.get("UNSPLASH_ACCESS_KEY", "")
PEXELS_API_KEY      = os.environ.get("PEXELS_API_KEY", "")
ANKI_CONNECT_URL    = os.environ.get("ANKI_CONNECT_URL", "http://127.0.0.1:8765")

# Unsplash free tier = 50 requests/hour
# Pexels free tier = 200 requests/hour
UNSPLASH_HOURLY_LIMIT = 45  # stay a little under to be safe
PEXELS_HOURLY_LIMIT = 190   # stay under 200 to be safe

# If True, will also try Pexels when Unsplash fails (requires PEXELS_API_KEY)
USE_PEXELS_FALLBACK = bool(PEXELS_API_KEY)

# Set to True for a dry run — Claude decides & prints what it would do,
# but won't actually fetch images or modify cards
DRY_RUN = False
# ────────────────────────────────────────────────────────────────────────────

claude = anthropic.Anthropic(
    api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
    base_url=os.environ.get("ANTHROPIC_BASE_URL", "http://localhost:6655/anthropic/"),
)

# Rate limit tracker
unsplash_requests_this_hour = 0
unsplash_hour_start = time.time()
unsplash_exhausted = False  # Track if Unsplash is out of credits

pexels_requests_this_hour = 0
pexels_hour_start = time.time()
pexels_exhausted = False  # Track if Pexels is out of credits


def anki_request(action, **params):
    payload = {"action": action, "version": 6, "params": params}
    response = requests.post(ANKI_CONNECT_URL, json=payload)
    result = response.json()
    if result.get("error"):
        raise Exception(f"AnkiConnect error: {result['error']}")
    return result["result"]


def get_all_decks():
    """Fetch all deck names from Anki."""
    deck_names = anki_request("deckNames")
    # Filter out default deck and any empty names
    return [d for d in deck_names if d and d != "Default"]


def select_deck_interactive():
    """Present deck menu and let user select."""
    decks = get_all_decks()

    if not decks:
        print("No decks found in Anki. Make sure Anki is running.")
        return None

    print("──────────────────────────────────────────────────")
    print("Available decks:")
    print("──────────────────────────────────────────────────")

    for i, deck in enumerate(decks, 1):
        print(f"  {i}. {deck}")

    print("──────────────────────────────────────────────────")

    while True:
        try:
            choice = input(f"\nSelect deck (1-{len(decks)}) or 'q' to quit: ").strip()

            if choice.lower() == 'q':
                return None

            choice_num = int(choice)
            if 1 <= choice_num <= len(decks):
                selected = decks[choice_num - 1]
                print(f"\n✓ Selected: {selected}\n")
                return selected
            else:
                print(f"Please enter a number between 1 and {len(decks)}")
        except ValueError:
            print("Please enter a valid number or 'q' to quit")
        except KeyboardInterrupt:
            print("\n\nCancelled.")
            return None


def get_all_notes(deck_name, log=print):
    """Fetch unique notes (not cards) to avoid processing reversed duplicates."""
    card_ids = anki_request("findCards", query=f'deck:"{deck_name}"')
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
    log(f"Deduplicated to {len(unique)} unique notes.\n")
    return unique


def claude_decide(front, back, previous_failed_queries=None):
    """
    Ask Claude whether this card suits an image and what to search for.
    Returns: (should_add_image: bool, search_query: str or None, alternative_queries: list)
    """
    failed_context = ""
    if previous_failed_queries:
        failed_context = f"\n\nPrevious searches that FAILED to find good images:\n" + "\n".join([f"- \"{q}\"" for q in previous_failed_queries])
        failed_context += "\n\nProvide a DIFFERENT search approach that avoids the problems above."

    prompt = f"""You are helping build a Korean language Anki deck with visual mnemonics.

Card front (Korean): {front}
Card back (meaning): {back}{failed_context}

Decide:
1. Would a photograph help memorize this word?
   ✓ GOOD: concrete nouns (사과/apple, 고양이/cat), visible actions (달리다/run), places (공원/park), food, objects, animals, body parts
   ✗ BAD: abstract concepts (사랑/love, 생각/thought), grammar particles (은/는), adverbs (정말/really), question phrases, numbers, colors alone

2. If yes, provide 3 alternative English search queries, ordered from most specific to most general.
   - Query 1: SPECIFIC context: "red apple on table"
   - Query 2: MEDIUM context: "apple fruit"
   - Query 3: BROAD/simple: "apple"

   Tips:
   - AVOID: text-heavy images, diagrams, illustrations
   - FOCUS: single clear subject, natural lighting
   - For actions: include "person" doing the action
   - For food: simpler is often better ("pasta" not "pasta dish dinner table")
   - For places: prefer exterior views or distinctive interiors
   - For objects: just the object name often works better than elaborate context

Examples:
- 책 (book) → ["open book on desk", "book pages", "book"]
- 커피 (coffee) → ["coffee cup on table", "coffee mug", "coffee"]
- 병원 (hospital) → ["hospital building", "modern hospital", "hospital"]
- 달리다 (to run) → ["person running outdoors", "runner jogging", "running"]

Respond in JSON only:
{{"should_add_image": true/false, "search_queries": ["query1", "query2", "query3"] or null}}"""

    message = claude.messages.create(
        model="anthropic--claude-4.5-sonnet",
        max_tokens=200,
        messages=[{"role": "user", "content": prompt}]
    )

    raw = message.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    data = json.loads(raw.strip())
    should_add = data.get("should_add_image", False)
    queries = data.get("search_queries") or []

    # Return first query as primary, others as alternatives
    primary_query = queries[0] if queries else None
    alternative_queries = queries[1:] if len(queries) > 1 else []

    return should_add, primary_query, alternative_queries


def fetch_unsplash_images(query, count=3, log=print):
    """Fetch top N Unsplash images for a query, respecting rate limits.
    Returns list of (image_url, image_bytes) tuples."""
    global unsplash_requests_this_hour, unsplash_hour_start, unsplash_exhausted

    # Check if we've already exhausted Unsplash this hour
    if unsplash_exhausted:
        # Check if the hour has reset
        if time.time() - unsplash_hour_start > 3600:
            unsplash_requests_this_hour = 0
            unsplash_hour_start = time.time()
            unsplash_exhausted = False
            log("  ⟳ Unsplash rate limit reset, back online!")
        else:
            return []  # Still exhausted, return empty

    # Reset window if an hour has passed
    if time.time() - unsplash_hour_start > 3600:
        unsplash_requests_this_hour = 0
        unsplash_hour_start = time.time()
        unsplash_exhausted = False

    # Check if we would hit the limit
    if unsplash_requests_this_hour >= UNSPLASH_HOURLY_LIMIT:
        log(f"  ⚠ Unsplash limit reached ({UNSPLASH_HOURLY_LIMIT}/hour). Switching to Pexels for remainder of hour.")
        unsplash_exhausted = True
        return []

    url = "https://api.unsplash.com/search/photos"
    params = {
        "query": query,
        "per_page": count,
        "orientation": "squarish",
        "client_id": UNSPLASH_ACCESS_KEY
    }
    resp = requests.get(url, params=params)
    unsplash_requests_this_hour += 1

    # Check Unsplash rate limit headers proactively
    remaining = int(resp.headers.get("X-Ratelimit-Remaining", 999))
    if remaining < 3:
        log(f"  ⚠ Unsplash rate limit almost exhausted ({remaining} left). Switching to Pexels.")
        unsplash_exhausted = True

    # Handle hard rate limit — 429 or empty body
    if resp.status_code == 429 or not resp.text.strip():
        log(f"  ⚠ Unsplash rate limit hit (HTTP {resp.status_code}). Switching to Pexels.")
        unsplash_exhausted = True
        return []

    if not resp.text.strip():
        return []

    data = resp.json()
    results = data.get("results", [])
    if not results:
        return []

    # Download all images
    images = []
    for result in results:
        try:
            image_url = result["urls"]["small"]
            image_resp = requests.get(image_url)
            if image_resp.status_code == 200:
                images.append((image_url, image_resp.content))
        except Exception as e:
            log(f"  ⚠ Failed to download one image: {e}")
            continue

    return images


def fetch_pexels_images(query, count=3, log=print):
    """Fetch top N Pexels images for a query.
    Returns list of (image_url, image_bytes) tuples."""
    global pexels_requests_this_hour, pexels_hour_start, pexels_exhausted

    if not PEXELS_API_KEY:
        return []

    # Check if we've already exhausted Pexels this hour
    if pexels_exhausted:
        # Check if the hour has reset
        if time.time() - pexels_hour_start > 3600:
            pexels_requests_this_hour = 0
            pexels_hour_start = time.time()
            pexels_exhausted = False
            log("  ⟳ Pexels rate limit reset, back online!")
        else:
            return []  # Still exhausted, return empty

    # Reset window if an hour has passed
    if time.time() - pexels_hour_start > 3600:
        pexels_requests_this_hour = 0
        pexels_hour_start = time.time()
        pexels_exhausted = False

    # Check if we would hit the limit
    if pexels_requests_this_hour >= PEXELS_HOURLY_LIMIT:
        log(f"  ⚠ Pexels limit also reached ({PEXELS_HOURLY_LIMIT}/hour). Both APIs exhausted!")
        pexels_exhausted = True
        return []

    url = "https://api.pexels.com/v1/search"
    headers = {"Authorization": PEXELS_API_KEY}
    params = {
        "query": query,
        "per_page": count,
        "orientation": "square"
    }

    try:
        resp = requests.get(url, headers=headers, params=params)
        pexels_requests_this_hour += 1

        if resp.status_code == 429:
            log(f"  ⚠ Pexels rate limit hit. Both APIs exhausted!")
            pexels_exhausted = True
            return []

        if resp.status_code != 200:
            return []

        data = resp.json()
        photos = data.get("photos", [])
        if not photos:
            return []

        # Download all images
        images = []
        for photo in photos:
            try:
                # Use medium size for consistency with Unsplash
                image_url = photo["src"]["medium"]
                image_resp = requests.get(image_url)
                if image_resp.status_code == 200:
                    images.append((image_url, image_resp.content))
            except Exception as e:
                log(f"  ⚠ Failed to download one Pexels image: {e}")
                continue

        return images

    except Exception as e:
        log(f"  ⚠ Pexels API error: {e}")
        return []


def claude_select_best_image(korean_word, meaning, search_query, images):
    """
    Use Claude vision to evaluate multiple images and pick the best one.
    Returns: (best_index: int or None, reasoning: str, suggested_alternative_query: str or None)
    """
    if not images:
        return None, "No images to evaluate", None

    # Build image content for Claude
    image_content = []
    for i, (url, img_bytes) in enumerate(images):
        b64_image = base64.b64encode(img_bytes).decode("utf-8")
        image_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": b64_image
            }
        })
        image_content.append({
            "type": "text",
            "text": f"\n--- Image {i+1} ---\n"
        })

    prompt = f"""You are selecting the best flashcard image for Korean language learning.

Korean word: {korean_word}
Meaning: {meaning}
Search query used: "{search_query}"

I've shown you {len(images)} images in order. Evaluate each based on:
1. CLARITY: Single clear subject, not cluttered or busy
2. RELEVANCE: Directly represents the concept (not metaphorical)
3. MEMORABILITY: Distinctive and easy to visualize later
4. SIMPLICITY: No text, minimal background, focused composition

Pick the BEST image (1, 2, or 3). If ALL images are poor quality, distracting, or irrelevant, respond with "none".

If you select "none", also provide an alternative search query that might work better.

Respond in JSON:
{{"selected": 1-3 or "none", "reason": "brief explanation", "alternative_query": "different search term if none selected"}}"""

    message_content = [{"type": "text", "text": prompt}] + image_content

    message = claude.messages.create(
        model="anthropic--claude-4.5-sonnet",
        max_tokens=250,
        messages=[{"role": "user", "content": message_content}]
    )

    raw = message.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    data = json.loads(raw.strip())
    selected = data.get("selected")
    reason = data.get("reason", "")
    alt_query = data.get("alternative_query")

    if selected == "none":
        return None, reason, alt_query

    # Convert to 0-indexed
    return int(selected) - 1, reason, None


def store_image_in_anki(filename, image_bytes):
    """Store image in Anki's media collection via AnkiConnect."""
    encoded = base64.b64encode(image_bytes).decode("utf-8")
    anki_request("storeMediaFile", filename=filename, data=encoded)


def update_card_extra_field(note_id, filename):
    """Update the Extra field of a note with an image tag."""
    img_html = f'<img src="{filename}" style="max-width:250px; border-radius:8px; margin-top:12px;">'
    anki_request("updateNoteFields", note={
        "id": note_id,
        "fields": {
            "Extra": img_html
        }
    })


def run_images(deck_name, dry_run=False, log_callback=None, stop_flag=None):
    """
    Run image adder on a deck. GUI-friendly entry point.

    Args:
        deck_name: Anki deck name to process
        dry_run: If True, preview without modifying cards
        log_callback: callable(str) for output (defaults to print)
        stop_flag: callable() returning True to abort early

    Returns:
        dict with keys: added, skipped, failed
    """
    log = log_callback or print
    should_stop = stop_flag or (lambda: False)

    log("── Anki Image Adder ──────────────────────────────")
    log(f"Deck: {deck_name}")
    log(f"Dry run: {dry_run}")
    log(f"Unsplash limit: {UNSPLASH_HOURLY_LIMIT}/hour")
    if USE_PEXELS_FALLBACK:
        log(f"Pexels limit: {PEXELS_HOURLY_LIMIT}/hour")
        log(f"Strategy: Use Unsplash until exhausted, then switch to Pexels")
    log(f"Max search retries: 3 (with alternative queries)")
    log("──────────────────────────────────────────────────\n")

    notes = get_all_notes(deck_name, log=log)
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

        fields = card.get("fields", {})
        front = fields.get("Front", {}).get("value", "").strip()
        back  = fields.get("Back",  {}).get("value", "").strip()
        note_id = card.get("note")

        # Skip cards that already have an image in Extra
        extra = fields.get("Extra", {}).get("value", "")
        if "<img" in extra:
            log(f"[{i+1}/{len(notes)}] SKIP (already has image): {front}")
            skipped += 1
            continue

        log(f"[{i+1}/{len(notes)}] {front} → {back}")

        try:
            # Get initial search queries from Claude
            should_add, primary_query, alternative_queries = claude_decide(front, back)

            if not should_add:
                log(f"  ✗ not visual, skipping")
                skipped += 1
                continue

            if dry_run:
                log(f"  [DRY RUN] would try searches: {[primary_query] + alternative_queries}")
                added += 1
                continue

            # Try up to 3 search attempts with different queries
            all_queries_to_try = [primary_query] + alternative_queries
            max_attempts = min(3, len(all_queries_to_try))

            success = False
            for attempt in range(max_attempts):
                if should_stop():
                    log("\n⏹ Stopped by user.")
                    break

                query = all_queries_to_try[attempt]

                if attempt == 0:
                    log(f"  ✓ search: \"{query}\"")
                else:
                    log(f"  ↻ retry {attempt+1}/{max_attempts}: \"{query}\"")

                # Fetch images - try Unsplash first, then Pexels if needed
                images = []

                # Try Unsplash first if not exhausted
                if not unsplash_exhausted:
                    images = fetch_unsplash_images(query, count=3, log=log)

                # If no results from Unsplash, try Pexels (either as fallback or if Unsplash exhausted)
                if not images and USE_PEXELS_FALLBACK:
                    if unsplash_exhausted:
                        log(f"  ↻ using Pexels (Unsplash exhausted)...")
                    else:
                        log(f"  ↻ trying Pexels...")
                    images = fetch_pexels_images(query, count=3, log=log)

                if not images:
                    if unsplash_exhausted and pexels_exhausted:
                        log(f"  ✗ both APIs exhausted, no more images available this hour")
                    else:
                        log(f"  ✗ no images found")
                    continue  # Try next query

                log(f"  📸 fetched {len(images)} images, asking Claude to pick best...")

                # Let Claude vision pick the best one
                best_idx, reason, alt_query = claude_select_best_image(front, back, query, images)

                if best_idx is None:
                    log(f"  ✗ Claude rejected all images: {reason}")

                    # If Claude suggests an alternative and we have attempts left
                    if alt_query and attempt < max_attempts - 1:
                        # Insert Claude's suggestion as next attempt
                        if attempt + 1 < len(all_queries_to_try):
                            all_queries_to_try[attempt + 1] = alt_query
                        else:
                            all_queries_to_try.append(alt_query)

                    continue  # Try next query

                # Success! Use this image
                log(f"  ✓ selected image {best_idx+1}: {reason}")

                _, image_bytes = images[best_idx]
                safe_query = query.replace(" ", "_").replace("/", "_")
                filename = f"anki_{safe_query}_{best_idx+1}.jpg"

                store_image_in_anki(filename, image_bytes)
                update_card_extra_field(note_id, filename)
                log(f"  ✓ added: {filename}")
                added += 1
                success = True
                break  # Exit retry loop

            if should_stop():
                break

            if not success:
                log(f"  ✗ failed after {max_attempts} attempts")
                failed += 1

            time.sleep(0.3)

        except Exception as e:
            log(f"  ✗ Error: {e}")
            failed += 1

    log("\n── Done ──────────────────────────────────────────")
    log(f"  Added:   {added}")
    log(f"  Skipped: {skipped}")
    log(f"  Failed:  {failed}")
    log("\n  API Usage:")
    log(f"    Unsplash: {unsplash_requests_this_hour}/{UNSPLASH_HOURLY_LIMIT} requests")
    if USE_PEXELS_FALLBACK:
        log(f"    Pexels:   {pexels_requests_this_hour}/{PEXELS_HOURLY_LIMIT} requests")
    log("──────────────────────────────────────────────────")

    return {"added": added, "skipped": skipped, "failed": failed}


def main():
    # Interactive deck selection
    deck_name = select_deck_interactive()
    if not deck_name:
        print("No deck selected. Exiting.")
        return

    run_images(deck_name, dry_run=DRY_RUN)


if __name__ == "__main__":
    # Parse command-line arguments
    parser = argparse.ArgumentParser(description='Add images to Anki cards using Claude vision')
    parser.add_argument('--dry-run', action='store_true', help='Preview without modifying cards')
    args = parser.parse_args()

    # Override config with command-line args
    if args.dry_run:
        DRY_RUN = True

    main()