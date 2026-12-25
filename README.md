# Karaikudi Land Finder

**An Instagram-to-leads pipeline that finds farmland and property listings in Karaikudi (Tamil Nadu), reads the details out of Tamil captions, audio and video, and turns them into a clean spreadsheet with one-tap Instagram DM links, so the buyer never has to share a phone number.**

> Built end to end with [Claude Code](https://claude.com/claude-code), Apify and Gemini. A real run of the pipeline produced the sample data shown below (anonymized).

---

## The problem

In Tamil Nadu, much of the land and property for sale is advertised only as Instagram Reels. That makes searching painful:

- The useful details (location, acreage, price, phone) are scattered across a **Tamil caption, the spoken audio and on-screen text** of each video.
- Searching Instagram by hand floods a personal feed with unrelated real-estate content.
- Replying by phone or WhatsApp means a stream of sales calls afterwards.
- Old posts stay up long after the property is sold, so it is hard to tell a live listing from a stale one.

## The solution

A three-phase pipeline. Each phase reads the previous phase's file and writes its own, so any phase can be rerun or inspected on its own.

```mermaid
flowchart LR
    A["Phase 1<br/>Scrape<br/>Apify actors"] -->|raw reels CSV| B["Phase 2<br/>Extract<br/>caption + Gemini audio/video"]
    B -->|structured listings CSV| C["Phase 3<br/>Outreach<br/>DM links + status"]
    C -->|leads CSV| D["You<br/>tap, paste, send"]
```

| Phase | What happens | Output |
|---|---|---|
| **1. Scrape** | Search Instagram by keyword or hashtag through Apify, without touching a personal feed | Raw reels (caption, video URL, owner, posted date, views, likes, comments) |
| **2. Extract** | Read each caption (Tamil translated to English). If location, price or land type is still missing, watch and listen to the video with Gemini. Add a trending score and "posted X ago" | One structured row per listing |
| **3. Outreach** | For listings where the price is unclear, generate a tappable `ig.me` DM link and a tailored message. Track who has been messaged so nobody gets a second DM | Leads file ready to work through on a phone or browser |

## Highlights

- **Reads Tamil captions, audio and video.** Caption first (cheap, accurate), then Gemini on the video only for rows still missing key fields.
- **Honest data.** A value that is not stated is `NA`; nothing is guessed. Gemini guesses that the post doesn't support (a crop type, a "DM for price") were overruled.
- **Prices normalised to lakhs**, with the unit kept next to it (`total`, `per acre`, `per cent`), plus the original text for reading.
- **Trending score** from views, likes, comments and shares (weighted ranks), so popular listings float to the top.
- **"Time on market" column.** The scrapers can't filter by date, so every row carries `posted_ago` (for example `7 months`) and you decide what looks stale.
- **No phone calls, ever.** Contact happens by Instagram DM only, from a link and message the pipeline prepares.
- **No repeat DMs.** The leads file remembers who has been messaged.
- **Cost aware.** Per-result pricing is documented, the project's rules make large runs ask for confirmation first, and the video step ran on the test data without hitting any rate limit.

---

## Phase 1: Scrape reels (Apify)

**Actor:** `apify/instagram-hashtag-scraper`, run in keyword mode so multi-word phrases work.

```json
{
  "hashtags": ["karaikudi farmland", "karaikudi agricultural land"],
  "keywordSearch": true,
  "resultsType": "posts",
  "resultsLimit": 5
}
```

**What I learned getting here** (details in [docs/phase-1.md](docs/phase-1.md)):

- `instagram-search-scraper` in `popular` mode gave mixed relevance: general Karaikudi videos for one term, listings from other regions for the other.
- Its `hashtag` mode returns hashtag *pages* (name and post count), not the posts under them.
- Hashtags can't be combined with AND, and the property hashtags for Karaikudi are tiny (one had 2 posts). Multi-word keyword search found real farmland listings.
- Reels from keyword search came back with caption, video URL, owner, posted date and engagement, which is everything Phase 2 needs.

**Output:** one CSV per run, saved under `outputs/phase1/` (not committed). Key columns:

| Column | Meaning |
|---|---|
| `shortCode`, `url` | Reel ID and link |
| `videoUrl`, `audioUrl` | Download links (they expire after a while) |
| `caption`, `hashtags` | Post text and tags |
| `ownerUsername`, `ownerFullName` | Who posted it |
| `timestamp` | When it was posted (UTC) |
| `videoPlayCount`, `likesCount`, `commentsCount`, `sharesCount` | Engagement (`likesCount = -1` means the poster hid likes) |
| `locationName`, `videoDuration` | Tagged place and clip length |
| `inputUrl` | Which search phrase found it |

Sample ([samples/phase1_scraped_sample.csv](samples/phase1_scraped_sample.csv)):

| shortCode | ownerUsername | timestamp | caption | views | likes | comments |
|---|---|---|---|---|---|---|
| POST06 | seller_05 | 2026-11-27 | `#karaikudi #konappattu #Farmland` | 100,379 | 834 | 14 |
| POST08 | seller_06 | 2026-11-26 | 🌿 காரைக்குடி – தேவகோட்டை அருகில் அருமையான விவசாய நிலம் விற்பனைக்கு! … | 47,183 | 191 | 19 |
| POST09 | seller_07 | 2026-12-25 | `#seller_07 #trail` | 52,328 | hidden | 0 |

Note how thin some captions are: two of three here say almost nothing. That is why Phase 2 also reads the video.

---

## Phase 2: Extract structured details

**Script:** [`scripts/phase2_build.py`](scripts/phase2_build.py) merges everything; [`scripts/phase2_video.py`](scripts/phase2_video.py) runs the Gemini audio/video step.

**How a row is filled in**

1. **Metadata** (username, posted date, hashtags, views and so on) comes straight from the Phase 1 CSV.
2. **Caption** supplies the property fields. Tamil is translated to English internally; only English values are written.
3. **Video and audio** are used only for rows still missing location, price or land type. The clip is downloaded, sent to **Gemini 3.5 Flash** with the caption, and **deleted straight after**. Gemini returns the English transcript, on-screen text and the fields as JSON.

**Rules that keep the data trustworthy**

| Rule | Detail |
|---|---|
| Not stated means `NA` | Price, size, phone and distance are never estimated |
| Price | Stored in **lakhs** with a unit (`total`, `per acre`, `per cent`). `DM for Price` when the post says call, DM or comment. `price_text` keeps the rupee amount as written, for example `₹12,00,000 per acre` |
| Land type | `Farmland`, `Commercial land`, `House/Villa` or `Residential plot` |
| Farmland subtype | Barren, coconut, paddy, dry land (punjai), other crops, or `NA` |
| Distance | Only if the post states it (for example `14 km`) |
| Trending | Rank each reel against the others on views (40%), likes (30%), comments (20%) and shares (10%); hidden likes are left out and the weights rescale. Top 25% are labelled `Trending` |
| Time on market | `days_since_posted` and `posted_ago` from the posted date |
| Duplicates | Merged by reel ID |

**Output:** `outputs/phase2/karaikudi-realtor-<YYYYMMDD-HHMM>.csv` (27 columns):

| Group | Columns |
|---|---|
| Listing | `reel_url`, `location`, `land_type`, `farmland_subtype`, `land_size`, `distance_from_karaikudi`, `other_details` |
| Price | `price_lakhs`, `price_unit`, `price_text` |
| Contact | `phone_number` |
| Poster | `ownerUsername`, `ownerFullName` |
| Timing | `posted_at`, `days_since_posted`, `posted_ago` |
| Popularity | `hashtags`, `views`, `likes`, `comments`, `shares`, `trending_score`, `trending` |
| Provenance | `is_listing`, `extracted_from` (`caption`, `video` or `caption+video`), `source_file`, `search_term` |

Sample ([samples/phase2_extracted_sample.csv](samples/phase2_extracted_sample.csv); names and phone numbers anonymized):

| location | land_type | land_size | price | trending | posted_ago | extracted_from |
|---|---|---|---|---|---|---|
| Saali, near Kundrakudi (Karaikudi) | Farmland | 1 acre 11 cents | `DM for Price` | Trending (86.5) | 7 months | caption+video |
| S.R. Pattinam, Kallupatti Road, Karaikudi | Farmland | 40 acres | 0.17 lakh per cent (₹17,000) | 28.1 | 0 days | caption |
| Near Karaikudi, Sivagangai district | Farmland | 50 acres | 12 lakh per acre (₹12,00,000) | 49.2 | 3 months | caption |
| Kalanivasal, Karaikudi | House/Villa | 2.10 cents | 60 lakh total (₹60,00,000) | Trending (83.2) | 12 months | caption+video |
| Konapattu, near Karaikudi | Farmland | 4.5 acres | `NA` | 58.9 | 28 days | caption+video |

What the video step added in the test run: one reel whose caption was only hashtags turned out to be a farmland listing with an acreage, a trees-and-borewell description and a phone number; three house listings with no price in the caption showed ₹30 to ₹87 lakh on screen.

---

## Phase 3: DM outreach (no calls, no repeats)

**Script:** [`scripts/phase3_dm.py`](scripts/phase3_dm.py)

**Which rows get a DM:** listings where the price is missing (`NA` or `DM for Price`) or has no unit. One DM per Instagram account.

**What each row gets**

- `send_dm`: a `=HYPERLINK(...)` to `https://ig.me/m/<username>` that opens the chat on a phone or in a browser.
- `ready_to_send_dm`: a short English message built from what is actually missing. The message never contains your phone number or name.

> *Hi! Saw your Reel about the 1 acre 11 cents farmland in Saali, near Kundrakudi (Karaikudi). Could you share the price (per acre or per cent)? Thank you.*
>
> *Hi! Saw your Reel about the farmland between Karaikudi and Devakottai. Could you share whether the ₹4,75,000 is the total price or per acre/per cent, the land size and the exact Google Maps location? Thank you.*

**No repeat DMs:** `dm_status` is `Not sent` or `Sent`. Every build reads `dm_status` from the earlier leads files, so an account marked `Sent` stays `Sent` and never gets a second link. Mark an account as sent with `python scripts/phase3_dm.py --sent <username>`.

**Output:** `outputs/phase3/karaikudi-realtor-leads-<YYYYMMDD-HHMM>.csv` (30 columns, in working order):

`ownerUsername`, `ownerFullName`, `location`, `posted_at`, `posted_ago`, `land_type`, `farmland_subtype`, `land_size`, `phone_number`, `other_details`, `price_text`, `price_lakhs`, `price_unit`, **`send_dm`**, **`ready_to_send_dm`**, **`dm_status`**, `distance_from_karaikudi`, `reel_url`, `trending`, `trending_score`, `views`, `likes`, `comments`, `shares`, `hashtags`, `profile_link`, `extracted_from`, `source_file`, `search_term`, `date_added`

Sample ([samples/phase3_leads_sample.csv](samples/phase3_leads_sample.csv)):

| ownerUsername | location | posted_ago | price_text | dm_status | send_dm |
|---|---|---|---|---|---|
| seller_02 | Saali, near Kundrakudi (Karaikudi) | 7 months | DM for Price | Not sent | `ig.me/m/seller_02` |
| seller_05 | Konapattu, near Karaikudi | 28 days | NA | Not sent | `ig.me/m/seller_05` |
| seller_06 | Between Karaikudi and Devakottai | 29 days | ₹4,75,000 (unit not stated) | Not sent | `ig.me/m/seller_06` |
| seller_08 | S.R. Pattinam, Kallupatti Road, Karaikudi | 0 days | ₹17,000 per cent | | |

On the test data, 5 of 13 listings needed a DM.

---

## Run it

The project was run through Claude Code with Apify connected as a tool; Gemini is called directly through its API. The scripts need only the Python standard library (Python 3.10+).

```bash
cp .env.example .env              # add GEMINI_API_KEY
# Phase 1: scrape with the Apify actor (input above); save results as CSV under outputs/phase1/
python scripts/phase2_video.py <work_dir> <shortCode> [<shortCode> ...]   # optional audio/video step
python scripts/phase2_build.py    # merge, extract values, trending score -> outputs/phase2/
python scripts/phase3_dm.py       # DM links + messages -> outputs/phase3/
python scripts/phase3_dm.py --sent <username>   # mark an account as messaged
```

Notes:

- Phase 1 is run in Apify (through Claude Code's Apify connection in this project); there is no Phase 1 script in the repo.
- Caption extraction was done by Claude reading each caption and writing the result to `data/extracted.json`, which `phase2_build.py` loads. The format is shown in [`samples/extracted.example.json`](samples/extracted.example.json). Gemini fills in video-only details.
- Scraping cost is per result (about $0.0026 each for the hashtag scraper on the free tier). Check the Apify actor page for current pricing.

## Repository layout

```
.
├── README.md
├── .env.example               # GEMINI_API_KEY, GEMINI_MODEL (copy to .env)
├── docs/
│   ├── why-what-how.md        # the original idea
│   ├── phase-1.md             # scraping approach, costs, dead ends
│   ├── phase-2.md             # extraction rules and columns
│   └── phase-3.md             # DM outreach and status tracking
├── scripts/
│   ├── phase2_video.py        # Gemini audio/video extraction
│   ├── phase2_build.py        # merge + normalise + trending score
│   └── phase3_dm.py           # DM links, messages, status
├── samples/                   # anonymized example output of each phase
└── outputs/, data/            # real data (git-ignored)
```

## Privacy and responsible use

- **Real data is never committed.** Scraped files, the extracted details (which include sellers' phone numbers) and `.env` are git-ignored. Everything in `samples/` is anonymized: handles replaced with `seller_NN`, names removed, phone numbers masked, reel IDs replaced.
- **Public posts only,** collected through Apify. Check Instagram's terms and the actor's terms before scraping at volume.
- **Every DM is sent by a person.** The pipeline only prepares a link and a message. Nothing is sent automatically, and first messages to accounts you don't follow land in their message requests, so send in small batches.

## Limitations

- Phase 1's scrapers have no date filter, so old reels are scraped and billed; `posted_ago` is there to judge freshness.
- Video links expire, so the video step must run soon after scraping.
- Gemini can mishear Tamil or misread on-screen text. The pipeline keeps `NA` over guesses, but spot-check the rows you plan to act on.
- The sample is small (13 reels from one run), so the trending score and the "5 of 13 need a DM" figure only show how the pipeline behaves, not market statistics.

## What I'd do next

- Add a Phase 1 script so the scrape is reproducible without a Claude Code session.
- Add a Phase 2 command that extracts captions in one step instead of through a hand-edited JSON file.
- Add a freshness filter and a "likely sold" flag.
- Add Tamil-language DM messages.
