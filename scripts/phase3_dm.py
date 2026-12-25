"""Phase 3: build the single local leads file (same layout as the Google Sheet) with
Instagram DM links, a ready-to-send message and a sent / not-sent status.

Usage:
  python phase3_dm.py                    # build outputs/phase3/karaikudi-realtor-leads-<timestamp>.csv
  python phase3_dm.py --sent user1 user2 # also mark these accounts as Sent

Who has been messaged is remembered from the `dm_status` column of the existing leads files
(an account marked Sent in any of them stays Sent). Status is only "Not sent" or "Sent".
Nothing is ever sent automatically.
"""
import csv, glob, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
P3 = os.path.join(ROOT, "outputs", "phase3")
DM_COLS = ["dm_needed", "dm_link", "profile_link", "ready_to_send_dm", "dm_status"]
SHEET_COLS = ["ownerUsername", "ownerFullName", "location", "posted_at", "posted_ago", "land_type",
              "farmland_subtype", "land_size", "phone_number", "other_details", "price_text", "price_lakhs",
              "price_unit", "send_dm", "ready_to_send_dm", "dm_status", "distance_from_karaikudi", "reel_url",
              "trending", "trending_score", "views", "likes", "comments", "shares", "hashtags", "profile_link",
              "extracted_from", "source_file", "search_term", "date_added"]
LAND = {"Farmland", "Commercial land", "Residential plot"}


def latest_phase2():
    files = sorted(glob.glob(os.path.join(ROOT, "outputs", "phase2", "karaikudi-realtor-*.csv")))
    if not files:
        raise SystemExit("no Phase 2 file found")
    return files[-1]


def read(path):
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


def write(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def missing_price(r):
    return r["price_lakhs"] in ("NA", "DM for Price")


def missing_unit(r):
    return not missing_price(r) and r["price_unit"] == "NA"


def vague_location(r):
    loc = r["location"]
    return loc == "Karaikudi" or loc.startswith(("Near", "Between"))


def message(r):
    land = r["land_type"] in LAND
    kind = {"Farmland": "farmland", "Commercial land": "land", "Residential plot": "plot"}.get(r["land_type"], "house")
    size = r["land_size"] if r["land_size"] != "NA" and land else ""
    loc = r["location"]
    where = (loc[0].lower() + loc[1:]) if loc.startswith(("Near", "Between")) else "in " + loc
    desc = f"{size + ' ' if size else ''}{kind} {where}"
    asks = []
    if missing_price(r):
        asks.append("the price (per acre or per cent)" if land else "the price")
    elif missing_unit(r):
        asks.append(f"whether the {r['price_text'].split(' (')[0]} is the total price or per acre/per cent")
    if land and r["land_size"] == "NA":
        asks.append("the land size")
    if vague_location(r):
        asks.append("the exact Google Maps location")
    asks_text = ", ".join(asks[:-1]) + " and " + asks[-1] if len(asks) > 1 else asks[0]
    return f"Hi! Saw your Reel about the {desc}. Could you share {asks_text}? Thank you."


def already_sent():
    """Accounts marked Sent in any existing leads file."""
    sent = set()
    for f in glob.glob(os.path.join(P3, "karaikudi-realtor-leads-*.csv")):
        for r in read(f):
            if r.get("dm_status") == "Sent":
                sent.add(r["ownerUsername"])
    return sent


def main():
    args = sys.argv[1:]
    path = latest_phase2()
    rows = read(path)
    os.makedirs(P3, exist_ok=True)

    sent = already_sent()  # read before the leads file is rewritten
    if args[:1] == ["--sent"]:
        for u in args[1:]:
            u = u.lstrip("@")
            sent.add(u)
            print("marked Sent:", u)

    stamp = os.path.basename(path)[len("karaikudi-realtor-"):-4]  # e.g. 20261225-2047
    added = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
    seen = set()
    for r in rows:
        u = r["ownerUsername"]
        needs = missing_price(r) or missing_unit(r)
        for c in DM_COLS:
            r[c] = ""
        r["send_dm"], r["date_added"] = "", added
        if not needs:
            continue
        r["dm_status"] = "Sent" if u in sent else "Not sent"
        if u in sent:
            r["dm_needed"] = "no (already sent)"
        elif u in seen:
            r["dm_needed"] = "no (same account as another row)"
        else:
            r["dm_needed"] = "yes"
            r["dm_link"] = f"https://ig.me/m/{u}"
            r["profile_link"] = f"https://www.instagram.com/{u}/"
            r["send_dm"] = f'=HYPERLINK("{r["dm_link"]}","Send DM")'
            r["ready_to_send_dm"] = message(r)
        seen.add(u)

    out3 = os.path.join(P3, f"karaikudi-realtor-leads-{stamp}.csv")
    write(out3, rows, SHEET_COLS)
    todo = [r for r in rows if r["dm_needed"] == "yes"]
    print(f"{os.path.basename(out3)}: {len(todo)} DM(s) ready")
    for r in todo:
        print(f"- @{r['ownerUsername']}\n  {r['dm_link']}\n  {r['ready_to_send_dm']}")


main()
