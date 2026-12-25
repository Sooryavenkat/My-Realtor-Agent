# Phase 1 — Instagram Scraping (Apify)

Status: **approach tested and fixed.** Rerun it at any volume by following this page.
Project overview: [why-what-how.md](why-what-how.md)

## Goal
Fetch Karaikudi farmland Reels through Apify and save them locally as CSV, without touching the personal Instagram feed.

## Setup (done)
- Apify plugin installed in Claude Code and signed in.
- Actor: **`apify/instagram-hashtag-scraper`**, about $0.0026 per result on the FREE tier.

## Approach

### Primary: multi-phrase keyword search (farmland)
```json
{
  "hashtags": ["karaikudi farmland", "karaikudi agricultural land"],
  "keywordSearch": true,
  "resultsType": "posts",
  "resultsLimit": 5
}
```

### Fallback: single hashtag (mostly houses and villas, less farmland)
```json
{
  "hashtags": ["karaikudirealestate"],
  "resultsType": "posts",
  "resultsLimit": 5
}
```

### Rules
- `keywordSearch: true` is what allows multi-word phrases. Without it the words merge into one hashtag.
- `resultsLimit` applies to each phrase. Total results = phrases × limit.
- Keep `resultsType: posts`. The Actor says hashtag reels are unreliable, and video posts still carry a `videoUrl`.
- Two hashtags can't be combined with AND. Add each phrase as its own entry.
- Phrases can't contain punctuation (`.`, `-`, `,`, `/`).
- The Actor says free usage covers only the first page of results, so a large `resultsLimit` may return fewer rows than asked.

### Old reels
The scrapers can't filter by date, so old reels are scraped (and billed) along with new ones. Phase 2 adds `days_since_posted` and `posted_ago` columns so you can see how long each listing has been up. See [phase-2.md](phase-2.md).

### Running at larger volume
Change only `resultsLimit` and, if wanted, add more phrases. Cost is about $0.0026 × phrases × limit, for example 2 phrases × 15 = about $0.08.

**Cost drivers:** the Actor charges per result written (about $0.0026 each), not per field. Selecting fewer output fields does **not** reduce cost; the `fields` option when downloading the CSV only trims the file. To spend less, lower `resultsLimit`, use fewer phrases, or use more specific phrases so fewer irrelevant rows are billed.

**Always ask before a large run.** Before starting, state the estimated cost and the result count, and wait for a yes. For example: "This will cost about $0.08 for 30 results (2 phrases × 15). Would you like to proceed?" Only then start the run, with `maxTotalChargeUsd` set slightly above the estimate as a cost cap. Small test runs of 5 per phrase (about $0.03) don't need this check.

## Output fields (confirmed)

| Field | Actor field |
|---|---|
| Reel URL | `url`, `shortCode` |
| Video download URL | `videoUrl` |
| Caption | `caption` |
| Poster username / name | `ownerUsername`, `ownerFullName` |
| Posted date | `timestamp` |
| Hashtags | `hashtags` (one column in the CSV) |
| Search term | `inputUrl` (keyword mode) or `search_term` (added in the CSV) |
| Views, likes, comments, shares | `videoPlayCount`, `likesCount`, `commentsCount`, `sharesCount` |
| Location, duration | `locationName`, `videoDuration` |

Known gaps and quirks:
- **Saves are not available.**
- `likesCount = -1` means the poster hid likes.
- Some rows have `error: restricted_page` but still contain full data. A row with `error: not_found` and no data should be dropped.
- Results are mixed. Roughly half the farmland rows are real listings near Karaikudi. Others are general posts, hashtag-only captions or other districts. Phase 2 filters these by caption.

## Saving the output

Folder: `outputs/phase1/`. One CSV per run, named `<YYYY-MM-DD>_<type>_<search-term>.csv`.

1. Take `datasetId` from the finished run.
2. Download the CSV from the dataset, selecting the fields above.
3. Merge the split `hashtags/0`, `hashtags/1`, … columns into one `hashtags` column.
4. Add a `search_term` column.
5. Save as UTF-8 with BOM so Tamil text opens correctly in Excel.

Current files:
- `2026-12-25_keyword_karaikudi-farmland-agricultural-land.csv` — farmland (8 posts, 5 per phrase)
- `2026-12-25_posts_karaikudirealestate.csv` — real estate (5 posts)

## Handoff to Phase 2
Phase 2 reads the CSVs in `outputs/phase1/`.
