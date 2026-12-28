"""Phase 2 build: merge Phase 1 CSVs + extracted property details into one CSV.

Usage: python phase2_build.py
Writes outputs/phase2/karaikudi-realtor-<YYYYMMDD-HHMM>.csv

EXTRACTED holds the property details read from each Reel's caption (Tamil
translated to English) and, where the caption lacked them, from the video/audio
(Gemini). Values not actually stated in the post are NA (nothing is guessed).
"""
import csv, glob, json, math, os, re
from datetime import datetime, timezone
from urllib.parse import unquote

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NA = "NA"

EXTRACTED = json.load(open(os.path.join(ROOT, "data", "extracted.json"), encoding="utf-8"))
# data/extracted.json is git-ignored (it holds sellers' contact details). Format: see samples/extracted.example.json.
# shortCode: [location, land_type, subtype, size, price, unit, phone, distance, other, extracted_from]

WEIGHTS = {"views": 40, "likes": 30, "comments": 20, "shares": 10}


def num(v):
    try:
        x = float(v)
        return None if x < 0 else x  # likes = -1 means hidden
    except (TypeError, ValueError):
        return None


def lakhs(p):
    """Rupee amount -> value in lakhs (1 lakh = 100,000). Text values (NA, DM for Price) pass through."""
    try:
        return f"{float(p) / 100000:g}"
    except ValueError:
        return p


def inr(n):
    """Indian digit grouping: 1200000 -> 12,00,000."""
    s = str(int(n))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def price_text(p, unit):
    """Price as the post states it, e.g. '₹17,000 per cent'. Text values pass through."""
    try:
        amount = "₹" + inr(float(p))
    except ValueError:
        return p
    return f"{amount} {unit}" if unit not in (NA, "total") else (amount if unit == "total" else amount + " (unit not stated)")


def time_since(ts):
    """(days, text) since the reel was posted, as of now. Shows how long a listing has been on the market."""
    d = (datetime.now(timezone.utc) - datetime.fromisoformat(ts.replace("Z", "+00:00"))).days
    if d < 30:
        text = f"{d} day{'s' if d != 1 else ''}"
    elif d < 365:
        m = int(d / 30.4 + 0.5)  # round half up, same as the Google Sheet formula
        text = f"{m} month{'s' if m != 1 else ''}"
    else:
        text = f"{d / 365:.1f} years"
    return d, text


def load():
    rows = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "phase1", "*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            if not r["shortCode"]:
                continue  # empty error row
            if r["shortCode"] in rows:
                continue  # duplicate across files
            r["_src"] = os.path.basename(f)
            rows[r["shortCode"]] = r
    return rows


def term(r):
    if r.get("search_term"):
        return r["search_term"]
    m = re.search(r"[?&]q=([^&]+)", r.get("inputUrl", ""))
    return unquote(m.group(1)) if m else NA


def main():
    rows = load()
    sk = os.path.join(ROOT, "data", "skipped.json")  # reels judged not a listing / outside Karaikudi (written by run_monthly.py)
    for sc in (json.load(open(sk, encoding="utf-8")) if os.path.exists(sk) else []):
        rows.pop(sc, None)
    missing = set(rows) - set(EXTRACTED)
    if missing:  # e.g. Gemini was down; they are retried on the next run
        print(f"WARNING: {len(missing)} reels have no extraction yet and are left out: {sorted(missing)}")
        for sc in missing:
            rows.pop(sc)
    recs = []
    for sc, r in rows.items():
        loc, lt, sub, size, price, unit, phone, dist, other, via = EXTRACTED[sc]
        recs.append({
            "reel_url": r["url"], "location": loc, "land_type": lt, "farmland_subtype": sub,
            "land_size": size, "price_lakhs": lakhs(price), "price_unit": unit, "price_text": price_text(price, unit), "phone_number": phone,
            "distance_from_karaikudi": dist, "other_details": other,
            "ownerUsername": r["ownerUsername"], "ownerFullName": r["ownerFullName"] or NA,
            "posted_at": r["timestamp"], "days_since_posted": time_since(r["timestamp"])[0],
            "posted_ago": time_since(r["timestamp"])[1], "hashtags": r["hashtags"] or NA,
            "views": num(r["videoPlayCount"]), "likes": num(r["likesCount"]),
            "comments": num(r["commentsCount"]), "shares": num(r.get("sharesCount")),
            "is_listing": "yes", "extracted_from": via, "source_file": r["_src"], "search_term": term(r),
        })
    # trending: weighted mid-rank percentile within this file
    for m in WEIGHTS:
        vals = [x[m] for x in recs if x[m] is not None]
        for x in recs:
            v = x[m]
            x["_r_" + m] = None if v is None else 100 * (sum(a < v for a in vals) + 0.5 * sum(a == v for a in vals)) / len(vals)
    for x in recs:
        have = {m: x["_r_" + m] for m in WEIGHTS if x["_r_" + m] is not None}
        x["trending_score"] = round(sum(WEIGHTS[m] * s for m, s in have.items()) / sum(WEIGHTS[m] for m in have), 1) if have else NA
    ranked = sorted((x for x in recs if x["trending_score"] != NA), key=lambda x: -x["trending_score"])
    top = {id(x) for x in ranked[: math.ceil(len(recs) * 0.25)]}
    for x in recs:
        x["trending"] = "Trending" if id(x) in top else ""
        for m in WEIGHTS:
            x[m] = NA if x[m] is None else int(x[m])
    recs.sort(key=lambda x: (-(x["trending_score"] if x["trending_score"] != NA else -1)))
    cols = ["reel_url", "location", "land_type", "farmland_subtype", "land_size", "price_lakhs", "price_unit", "price_text",
            "phone_number", "distance_from_karaikudi", "other_details", "ownerUsername", "ownerFullName",
            "posted_at", "days_since_posted", "posted_ago", "hashtags", "views", "likes", "comments", "shares", "trending_score", "trending",
            "is_listing", "extracted_from", "source_file", "search_term"]
    out_dir = os.path.join(ROOT, "outputs", "phase2")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"karaikudi-realtor-{datetime.now():%Y%m%d-%H%M}.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(recs)
    print(path, len(recs), "rows")


if __name__ == "__main__":
    main()
