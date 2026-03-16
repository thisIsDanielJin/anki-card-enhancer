# Anki Card Enhancer

Simple tools to automatically add etymology breakdowns and images to your Korean Anki cards.

## Quick Start

### Easy Way (Interactive Menu)

Just run this command:

```bash
~/Documents/anki\ scripts/anki.sh
```

You'll get a nice menu:
```
╔════════════════════════════════════════╗
║        Anki Card Enhancer              ║
╚════════════════════════════════════════╝

  1) Add etymology (word breakdowns)
  2) Add images
  3) Add both (parallel)

  Dry Run Mode (preview only):
  4) Preview etymology
  5) Preview images

  Force Update:
  6) Re-analyze etymology (all cards)
  7) Replace images (all cards)

  0) Exit
```

### Command Line (For Advanced Users)

If you prefer typing commands:

```bash
# Preview what would be added
python3 ~/Documents/anki\ scripts/anki_etymology_adder.py --dry-run
python3 ~/Documents/anki\ scripts/anki_image_adder.py --dry-run

# Actually add content
python3 ~/Documents/anki\ scripts/anki_etymology_adder.py
python3 ~/Documents/anki\ scripts/anki_image_adder.py

# Force update existing cards
python3 ~/Documents/anki\ scripts/anki_etymology_adder.py --force
```

## Setup (One-Time)

### 1. Make sure Anki is running with AnkiConnect

AnkiConnect add-on code: **2055492159**

### 2. Install Python packages (if not already done)

```bash
pip install requests anthropic
```

### 3. Verify your card template has the Extra field

In Anki: Browse → Cards → Back Template should include `{{Extra}}`

## Optional: Create a Simple Alias

Add this to your `~/.zshrc` or `~/.bashrc`:

```bash
alias anki-helper='~/Documents/anki\ scripts/anki.sh'
```

Then you can just type:
```bash
anki-helper
```

## What Each Tool Does

### Etymology Adder
- Analyzes Korean word structure
- Breaks down Sino-Korean compounds (한자어)
- Shows what each component means
- Example: 세수 → 洗 (wash) + 水 (water)

### Image Adder
- Decides if a word benefits from an image
- Fetches top 3 candidates from Unsplash
- Uses Claude vision to pick the best one
- Adds clear, memorable images to cards

## Tips

- **Start with dry run** to preview what will be added
- **Etymology is fast** (~1 second per card)
- **Images are slower** (~5 seconds per card, rate limited)
- **Run both in parallel** to save time
- Scripts skip cards that already have content (unless you force update)

## Troubleshooting

**"AnkiConnect error"**
→ Make sure Anki is open

**"No notes found"**
→ Check the DECK_NAME in the Python files matches your deck

**Rate limit hit**
→ Image script will auto-pause and resume after 60 minutes

## Extending to Other Tasks

The menu script (`anki.sh`) can be easily adapted for other repetitive tasks:
1. Copy `anki.sh` to a new file
2. Update the menu options
3. Point to your other Python scripts
4. Done!
