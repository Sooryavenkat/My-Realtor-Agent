# Phase 2 — Extract Property Details from Phase 1 CSVs

Status: **test run done** on the two Phase 1 files (13 rows). Output: `outputs/phase2/karaikudi-realtor-20261225-2047.csv`.
Scripts: `scripts/phase2_video.py` (Gemini audio/video step, model set by `GEMINI_MODEL` in `.env`) and `scripts/phase2_build.py` (merge, trending score, write CSV).
Note: `phase2_build.py` reads the extracted caption/video values from `data/extracted.json` (git-ignored because it holds sellers' contact details; format in `samples/extracted.example.json`). A new Phase 1 file needs its own entries there first.
Previous phase: [phase-1.md](phase-1.md) · Overview: [why-what-how.md](why-what-how.md)

## Goal
Read the Phase 1 CSVs and produce one clean CSV of structured property enquiry details, one row per Reel.

## Input
Both files in `outputs/phase1/` (used as they are; **Phase 1 is not rerun**):
- `2026-12-25_keyword_karaikudi-farmland-agricultural-land.csv` (farmland)
- `2026-12-25_posts_karaikudirealestate.csv` (real estate)

## Output
`outputs/phase2/karaikudi-realtor-<YYYYMMDD-HHMM>.csv` (new folder). CSV, UTF-8 with BOM so it opens correctly in Excel. Both inputs are merged into this one file.

---

## How the details are extracted

Order of sources, per row:

1. **Phase 1 CSV columns** for the metadata fields (username, full name, posted date, hashtags, views, likes, comments, shares).
2. **Caption** for the property fields. Tamil captions are translated to English internally. Only English values go in the output.
3. **Audio and video** only for rows where the caption still lacks **location, price or land type**. Spoken and on-screen price is read here too.

Each row records where its details came from (`extracted_from`: `caption`, `video`, or `caption+video`).

### Audio/video step
- Needs a Gemini API key (Gemini Flash, per the main plan) stored in a local `.env` file. The key is never pasted into chat or committed.
- Download the clip from `videoUrl`, send it with the caption, and **delete the temporary `.mp4` right after**.
- Video links from Instagram usually expire. If a link no longer works, the row is **not** rerun through Phase 1. It keeps its caption-only result and gets `extracted_from = caption` and a note in `other_details`.

---

## Output columns

| Column | Content |
|---|---|
| `reel_url` | Reel link (`url`) |
| `location` | Exact place if possible (town, village, area, district), in English |
| `land_type` | `Farmland`, `Commercial land`, `House/Villa`, `Residential plot` or `NA` |
| `farmland_subtype` | For farmland only: barren (thari nilam), coconut, paddy/rice, other crops, or `NA` |
| `land_size` | Size with unit (acres or cents), or `NA` |
| `price` | The number as stated, or `DM for Price`, or `NA` |
| `price_unit` | `total`, `per cent` or `per acre`, matching what the post states |
| `phone_number` | If mentioned in the caption, audio or video, else `NA` |
| `distance_from_karaikudi` | Only if stated (for example `14 km`), else `NA` |
| `other_details` | Water, electricity, road access, documents, nearby landmarks, extraction notes |
| `ownerUsername` | From Phase 1 |
| `ownerFullName` | From Phase 1 |
| `posted_at` | From `timestamp` |
| `days_since_posted`, `posted_ago` | Time since the reel was posted (see "Time on the market") |
| `hashtags` | From Phase 1 |
| `trending_score` | 0–100, see below |
| `trending` | `Trending` or blank |
| `extracted_from` | `caption`, `video` or `caption+video` |
| `search_term` | From Phase 1 |

### Price rules
- `price_text` shows the price as the post states it, in rupees with Indian digit grouping (for example `₹17,000 per cent`, `₹60,00,000`). It is for reading; `price_lakhs` is the one to sort and compare on.
- **Price is always in lakhs** (1 lakh = ₹100,000). The column is `price_lakhs`. Examples: ₹12,00,000 per acre becomes `12` with `per acre`; ₹17,000 per cent becomes `0.17` with `per cent`.
- Price is stated: put the number in `price` and the unit in `price_unit`. A post that says "₹2 lakh per acre" gives `price = 2,00,000`, `price_unit = per acre`.
- Caption or video says DM, comment or call for the price: `price = DM for Price`, `price_unit = NA`.
- Nothing stated anywhere: `price = NA`, `price_unit = NA`.

### Trending rules
- Rank each Reel against all rows in the combined file on views, likes, comments and shares. Missing metrics (such as hidden likes) are left out and the weights re-scale.
- Weights: **views 40%, likes 30%, comments 20%, shares 10%**.
- `trending_score` is the weighted rank, scaled 0–100. The top 25% of rows get `Trending`.
- The score is not adjusted for post age.

---

## Time on the market (old listings may be sold)
Old reels are **not dropped**. Instead each row shows how long ago the reel was posted, so you can judge how long the property has been on the market:
- `days_since_posted`: days between the posted date and today.
- `posted_ago`: the same in words (`19 days`, `7 months`, `1.1 years`).
- The scrapers used in Phase 1 have no date filter (only the Reel Scraper has one, and only per profile), so old reels can't be excluded at the source.
- The values are fixed as of the build date. Rebuild to refresh them.
- The longer a listing has been up, the more likely it is sold or stale. Sort or filter on `days_since_posted` before sending a DM.

## Row handling
- Drop the empty error row (no data).
- Merge duplicates across the two files by Reel ID (`shortCode`).
- Keep every other row. Posts with no property details (hashtag-only captions) and listings outside Karaikudi are dropped.

## Steps
1. Read both CSVs, drop the error row, merge duplicates.
2. Extract the property fields from each caption.
3. For rows still missing location, price or land type, run the audio/video step.
4. Compute `trending_score` and `trending`.
5. Write `outputs/phase2/karaikudi-realtor-<timestamp>.csv`.
6. Spot-check a few rows against the original captions and report the results, including any rows left as `NA`.

## Before running (needs your OK)
- [ ] You approve this plan.
- [ ] A Gemini API key is saved in a local `.env` file (only for step 3).
- [ ] Confirm the points below.

