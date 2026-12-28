# How to run (monthly)

## One-time setup
Put your keys in `.env` (project root). Never commit this file.
```
APIFY_TOKEN=...
GEMINI_API_KEY=...
```

## Run
From the project folder:
```powershell
python scripts/run_monthly.py
```
Optional:
- `--dry-run` shows your Apify balance and the cost estimate only. Nothing is spent.
- `--limit 13` sets the results per phrase. The default is 25 (2 phrases = 50 results, about $0.13).

## Approve
The script prints your Apify balance (limit, used, remaining) and the estimated cost, then asks once:
```
Approve this spend and run everything? [y/N]
```
Type `y` and press Enter to start. Anything else cancels and spends nothing.
After that it runs all steps by itself: scrape, extract details, build the sheet, build the DM leads.

## Find the final file
The last lines of the run print the path. It is always the newest file in:
```
outputs/phase3/karaikudi-realtor-leads-<timestamp>.csv
```
Open it in Excel or upload it to Google Sheets. Send your DMs from the `dm_link` / `ready_to_send_dm` columns.

## Mark DMs as sent
Either edit the `dm_status` column in the sheet, or run:
```powershell
python scripts/phase3_dm.py --sent username1 username2
```
Accounts marked `Sent` are remembered and skipped as "already sent" in later runs.
