# Phase 3 — Instagram DM Outreach (links + status tracking)

Status: **built and tested** on the current Phase 2 file (5 DMs ready, none sent).
Previous phase: [phase-2.md](phase-2.md) · Script: `scripts/phase3_dm.py`

## Goal
For listings where the price is not clear, give a one-click Instagram DM link and a ready-to-send message, and track who has been messaged so the same person is never messaged twice. No phone calls or WhatsApp, so no sales calls. You send every DM yourself; nothing is sent automatically.

## Output (local only)

`outputs/phase3/karaikudi-realtor-leads-<timestamp>.csv`, one row per reel, 30 columns in this order:

`ownerUsername`, `ownerFullName`, `location`, `posted_at`, `posted_ago`, `land_type`, `farmland_subtype`, `land_size`, `phone_number`, `other_details`, `price_text`, `price_lakhs`, `price_unit`, `send_dm`, `ready_to_send_dm`, `dm_status`, `distance_from_karaikudi`, `reel_url`, `trending`, `trending_score`, `views`, `likes`, `comments`, `shares`, `hashtags`, `profile_link`, `extracted_from`, `source_file`, `search_term`, `date_added`

- **Nothing is uploaded to Google Drive or Google Sheets automatically.** If you want the data in a Google Sheet, upload the CSV yourself. Claude does not touch your Google account for this project.
- `send_dm` is a `=HYPERLINK(...)` link to `https://ig.me/m/<ownerUsername>`. It is clickable in Excel and Google Sheets. In a plain text viewer it shows as a formula.
- `dm_status` is `Not sent` or `Sent` for rows that need a DM, and blank for rows that don't.
- `posted_ago` is fixed as of the build date. If you upload to Google Sheets and want it to update daily, use a formula there.
- The Phase 2 file is left unchanged (it is the input for this step).

## Which rows get a DM
Land **and** house listings where:
- the price is missing (`NA` or `DM for Price`), or
- a price is given but its unit is missing (not stated as total, per acre or per cent).

Only the first row per Instagram account gets a `send_dm` link and message. Accounts already marked `Sent` show `Sent` and no link.

The message also asks for the land size if it is missing, and the exact Google Maps location if the location is vague.

## The message
Built from what is missing, in English, with no phone number or name. Examples from the current data:

> Hi! Saw your Reel about the 4.5 acres farmland in Konapattu, near Karaikudi. Could you share the price (per acre or per cent)? Thank you.

> Hi! Saw your Reel about the farmland between Karaikudi and Devakottai. Could you share whether the ₹4,75,000 is the total price or per acre/per cent, the land size and the exact Google Maps location? Thank you.

## Tracking (no repeat DMs)
There is no separate tracker file. The `dm_status` column in the leads files is the memory.
- Each build reads `dm_status` from the existing `outputs/phase3/karaikudi-realtor-leads-*.csv` files. An account marked `Sent` in any of them stays `Sent`, so new reels from that account arrive as Sent and are never given a DM link again.
- **Mark as sent** any of these ways:
  - tell Claude "I sent DM to <username>", or
  - run `python scripts/phase3_dm.py --sent <username> [<username> ...]`, or
  - change `dm_status` to `Sent` in the local leads CSV (the next build keeps it).
- If you mark `Sent` in a copy you uploaded to Google Sheets, that does **not** reach the local file. Tell Claude which accounts, or edit the local CSV too.
- Do not delete old leads files: they hold the record of who has been messaged.

## How to use
1. Run Phase 2 to get the latest `outputs/phase2/karaikudi-realtor-<timestamp>.csv`.
2. Run `python scripts/phase3_dm.py`. It writes the Phase 3 file to `outputs/phase3/`.
3. Filter `dm_status = Not sent`, copy `ready_to_send_dm`, click `send_dm`, paste and send.
4. Mark the account as sent (see above).

## Notes
- `ig.me` links open the chat when you are logged in to Instagram. If one doesn't open, use `profile_link` and tap Message. (`profile_link` is only filled for rows with a DM link.)
- First messages to accounts you don't follow usually land in their "message requests". Instagram may limit new-account messages per day; send in small batches. I can't confirm the limits.

## Current state
5 accounts ready on the test data, all `Not sent`. (Account names are not listed here because they are real third-party Instagram accounts.)
