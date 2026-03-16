# Anki Image Adder - Improvements Made

## Latest Changes (2026-03-02) - Major Stability Improvements

### 1. **Multiple Search Queries with Automatic Retries** 🎯
**Claude now generates 3 alternative search queries per word, from specific to general**

- Query strategy: Specific → Medium → Broad
- Example for "병원 (hospital)":
  - Query 1: "hospital building exterior" (specific context)
  - Query 2: "modern hospital" (medium context)
  - Query 3: "hospital" (broad/simple)
- Automatically tries up to 3 different queries before giving up
- Much higher success rate for difficult-to-find words

### 2. **Claude-Suggested Alternative Searches** 🔄
**If images are rejected, Claude can suggest better search terms**

- When Claude rejects all images from a search, it analyzes why they failed
- Suggests an alternative query that might work better
- This alternative is automatically tried as the next attempt
- Helps recover from poorly worded initial searches

### 3. **Pexels as Backup Image Source** 📸
**Optional second image source when Unsplash fails**

- Unsplash sometimes lacks specific images (Korean items, cultural objects, etc.)
- Pexels API can be enabled as automatic fallback
- Free tier: 200 requests/hour (much higher than Unsplash's 50/hour)
- Enable by adding `PEXELS_API_KEY` in config
- Automatically tries Pexels whenever Unsplash returns no results

### 4. **Smarter, Simpler Search Queries** 🎨
**Simplified query generation for better results**

- Removed overly elaborate context that confuses search engines
- Examples of improvements:
  - ❌ "dinner table evening meal" → ✅ ["dinner table", "evening dinner", "dinner"]
  - ❌ "leather bag on table" → ✅ ["leather bag", "handbag closeup", "bag"]
  - ❌ "hospital building exterior entrance" → ✅ ["hospital building", "hospital exterior", "hospital"]
- Objects use simpler, more direct terms
- Places prefer clear exterior or interior views

## Expected Results

### Before These Improvements:
```
[5/166] 저녁 → evening / dinner
  ✓ search: "dinner table evening meal"
  ✗ no images found on Unsplash

[47/166] 병원 → hospital
  ✓ search: "hospital building exterior entrance"
  ✗ no images found on Unsplash

[62/166] 가방 → bag
  ✓ search: "leather bag on table"
  ✗ no images found on Unsplash

[74/166] 의자 → chair
  ✓ search: "wooden chair side view"
  ✗ no images found on Unsplash
```

### After These Improvements:
```
[5/166] 저녁 → evening / dinner
  ✓ search: "dinner table"
  ↻ trying Pexels...
  📸 fetched 3 images, asking Claude to pick best...
  ✓ selected image 2: Clear dinner table setting with food

[47/166] 병원 → hospital
  ✓ search: "hospital building"
  📸 fetched 3 images, asking Claude to pick best...
  ✓ selected image 1: Modern hospital exterior

[62/166] 가방 → bag
  ✓ search: "leather bag"
  📸 fetched 3 images, asking Claude to pick best...
  ✓ selected image 3: Simple brown leather handbag
```

## New Output Indicators

When running, you'll see:
- `✓ search: "query"` - Initial search attempt
- `↻ retry 2/3: "alternative query"` - Trying next fallback query
- `↻ trying Pexels...` - Using Pexels fallback (if enabled)
- `✓ selected image N: reason` - Successfully found and added image
- `✗ failed after 3 attempts` - Exhausted all retry strategies

## Usage

Same as before:
```bash
cd ~/Documents/anki\ scripts
python anki_image_adder.py
```

Dry run to preview (recommended first):
```bash
python anki_image_adder.py --dry-run
```

## Optional: Enable Pexels Fallback

Highly recommended for better coverage:

1. Get free API key: https://www.pexels.com/api/
2. Edit `anki_image_adder.py` line 26
3. Set `PEXELS_API_KEY = "your-key-here"`
4. Script automatically uses it as fallback when Unsplash fails

## Technical Details

- **Max retry attempts**: 3 per card (with different queries)
- **Images evaluated per query**: 3 (Claude vision picks best)
- **Unsplash rate limit**: 45/hour (stays under 50 limit)
- **Pexels rate limit**: 200/hour (if enabled)
- **Query generation**: Specific → Medium → Broad strategy
- **Adaptive search**: Claude suggests alternatives when images rejected
- **Image evaluation**: Same high-quality Claude vision filtering

---

## Previous Changes (2026-02-25)

### Option C: Better Search Query Generation
**Enhanced Claude prompting for more specific, visual search queries**

- Added detailed examples of good/bad candidates (concrete nouns ✓, abstract concepts ✗)
- Included specific guidance for search queries:
  - "red apple on table" instead of just "apple"
  - "person running in park" for actions
  - "bowl of" or "plate of" for food items
- Added clear examples in the prompt to guide better decisions
- Increased max_tokens from 100 to 150 for more detailed responses

**Result**: Should generate much more specific search queries that return clearer, more relevant images.

### Option A: Claude Vision for Image Selection
**Added AI-powered image quality evaluation**

- Now fetches top 3 images from Unsplash instead of just 1
- New `claude_select_best_image()` function uses Claude's vision capabilities to:
  - Evaluate all 3 images for clarity, relevance, memorability, and simplicity
  - Pick the best one based on the Korean word context
  - Reject all images if none are suitable
  - Provide reasoning for the selection

- Evaluation criteria:
  1. **CLARITY**: Single clear subject, not cluttered
  2. **RELEVANCE**: Directly represents the concept
  3. **MEMORABILITY**: Distinctive and easy to visualize
  4. **SIMPLICITY**: No text, minimal background

**Result**: Much higher quality image selection - rejects poor/irrelevant images and picks the most suitable one from multiple options.

## Note on API Usage

- Each card now makes 2-4 Claude API calls (decision + 1-3 vision selections for retries)
- Slightly slower but dramatically higher success rate
- Still respects Unsplash rate limits (45/hour)
- Pexels adds 200/hour additional capacity if enabled

