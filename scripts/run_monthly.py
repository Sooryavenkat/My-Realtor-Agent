"""Monthly one-command run: Apify balance -> ONE cost approval -> scrape -> extract -> build sheet -> DM leads.

Usage:
  python scripts/run_monthly.py                # asks for approval once, then runs everything
  python scripts/run_monthly.py --limit 25     # results per search phrase (default 25)
  python scripts/run_monthly.py --dry-run      # show balance + cost estimate only, spend nothing

Needs in .env:  APIFY_TOKEN, GEMINI_API_KEY  (GEMINI_MODEL optional).
Steps: 1 Phase 1 scrape (Apify API)  2 caption extraction (Gemini, replaces the manual Claude step)
       3 video extraction for reels still missing location/price/type (Gemini)
       4 phase2_build.py   5 phase3_dm.py
Nothing is ever sent on Instagram. You open the final file, send the DMs, then mark them with
  python scripts/phase3_dm.py --sent <username> [...]   (or edit dm_status in the sheet).
"""
import argparse, csv, glob, json, os, re, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime
from urllib.parse import quote

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

PHRASES = ["karaikudi farmland", "karaikudi agricultural land"]
ACTOR = "apify~instagram-hashtag-scraper"
COST_PER_RESULT = 0.0026
NA = "NA"
P1_COLS = ["shortCode", "url", "type", "productType", "videoUrl", "caption", "ownerUsername", "ownerFullName",
           "timestamp", "hashtags", "inputUrl", "videoPlayCount", "likesCount", "commentsCount", "sharesCount",
           "locationName", "videoDuration", "error", "errorDescription", "search_term"]
CAPTION_PROMPT = """You extract land/property listing details from an Instagram post caption (Karaikudi, Tamil Nadu, India).
The caption may be Tamil or English. Translate everything to English. Never guess: use null when not stated.
Caption:
---
{caption}
---
Return ONLY JSON with these keys:
{{"is_listing": true if this is a property/land/house for sale, else false,
 "near_karaikudi": false ONLY if the post clearly refers to a place far from Karaikudi / another district, else true,
 "location": "most exact place stated (village/area/town, district) or null",
 "land_type": "Farmland | Commercial land | House/Villa | Residential plot | null",
 "farmland_subtype": "barren/thari nilam | coconut | paddy/rice | other crops (name) | null",
 "land_size": "number with unit (acres/cents/sq ft) or null",
 "price": "digits only in rupees, e.g. 1200000 (convert '12 lakh' to 1200000), or 'DM for Price' if told to call/DM/comment, or null",
 "price_unit": "total | per cent | per acre | null",
 "phone_number": "digits if present, else null",
 "distance_from_karaikudi": "as stated, e.g. '14 km', else null",
 "other_details": "water, electricity, road, documents, facing, landmarks, seller, etc."}}"""


# ---------- helpers ----------
def env(name, default=None):
    if os.environ.get(name):
        return os.environ[name]
    p = os.path.join(ROOT, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            m = re.match(rf"\s*{name}\s*=\s*(.*?)\s*$", line)
            if m and m.group(1):
                return m.group(1).strip("\"'")
    return default


def http(url, token=None, body=None, method=None, headers=None, timeout=120):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def step(n, msg):
    print(f"\n=== Step {n}: {msg} ===")


# ---------- Apify ----------
def apify_balance(token):
    d = http("https://api.apify.com/v2/users/me/limits", token)["data"]
    cap = d.get("limits", {}).get("maxMonthlyUsageUsd")
    used = d.get("current", {}).get("monthlyUsageUsd")
    cycle = d.get("monthlyUsageCycle", {})
    return cap, used, cycle.get("endAt")


def scrape(token, limit, cap_usd):
    inp = {"hashtags": PHRASES, "keywordSearch": True, "resultsType": "posts", "resultsLimit": limit}
    run = http(f"https://api.apify.com/v2/acts/{ACTOR}/runs?maxTotalChargeUsd={cap_usd:.2f}", token, inp, "POST")["data"]
    print("Apify run started:", run["id"])
    while run["status"] in ("READY", "RUNNING"):
        time.sleep(10)
        run = http(f"https://api.apify.com/v2/actor-runs/{run['id']}", token)["data"]
        print("  status:", run["status"])
    if run["status"] not in ("SUCCEEDED", "ABORTED"):
        raise SystemExit(f"Apify run ended with status {run['status']}")
    items = http(f"https://api.apify.com/v2/datasets/{run['defaultDatasetId']}/items?format=json&clean=true", token, timeout=300)
    print(f"Scraped {len(items)} rows. Billed this run: ${run.get('usageTotalUsd', '?')}")
    return items


def save_phase1(items):
    rows = []
    for it in items:
        if not it.get("shortCode"):
            continue  # empty error row
        r = {c: it.get(c, "") for c in P1_COLS}
        h = it.get("hashtags") or []
        r["hashtags"] = ", ".join(h) if isinstance(h, list) else h
        m = re.search(r"[?&]q=([^&]+)", it.get("inputUrl") or "")
        r["search_term"] = re.sub(r"%20|\+", " ", m.group(1)) if m else ""
        for c in P1_COLS:
            if r[c] is None:
                r[c] = ""
        rows.append(r)
    d = os.path.join(ROOT, "outputs", "phase1")
    os.makedirs(d, exist_ok=True)
    name = f"{datetime.now():%Y-%m-%d}_keyword_{'-'.join(p.replace(' ', '-') for p in PHRASES)}.csv"
    path = os.path.join(d, name)
    if os.path.exists(path):
        path = path.replace(".csv", f"-{datetime.now():%H%M}.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=P1_COLS)
        w.writeheader()
        w.writerows(rows)
    print("Saved", path, f"({len(rows)} rows)")
    return rows


# ---------- Gemini caption extraction ----------
def gemini_json(prompt, key, model):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
    for attempt in range(5):
        try:
            r = http(url, body=body, headers={"x-goog-api-key": key}, timeout=180)
            return json.loads(r["candidates"][0]["content"]["parts"][0]["text"])
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(15 * (attempt + 1))
                continue
            raise
        except (TimeoutError, urllib.error.URLError, OSError):
            if attempt < 4:
                time.sleep(15 * (attempt + 1))
                continue
            raise


def clean(v):
    return NA if v is None or str(v).strip().lower() in ("", "null", "none", "na", "n/a") else str(v).strip()


def to_entry(x, via):
    """Gemini JSON -> [location, land_type, subtype, size, price, unit, phone, distance, other, extracted_from]"""
    price = clean(x.get("price"))
    if price != NA and price != "DM for Price":
        digits = re.sub(r"[^\d.]", "", price)
        price = digits if digits else NA
    unit = clean(x.get("price_unit"))
    if price in (NA, "DM for Price") or unit not in ("total", "per cent", "per acre"):
        unit = NA
    return [clean(x.get("location")), clean(x.get("land_type")), clean(x.get("farmland_subtype")),
            clean(x.get("land_size")), price, unit, clean(x.get("phone_number")),
            clean(x.get("distance_from_karaikudi")), clean(x.get("other_details")), via]


def merge(cap, vid):
    """Keep caption values; fill NA ones from the video."""
    out = [c if c != NA else v for c, v in zip(cap[:9], vid[:9])]
    if cap[4] == NA and vid[4] != NA:
        out[5] = vid[5]
    return out + ["caption+video"]


def load_json(path, default):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def extract(rows, key, model):
    ext_path = os.path.join(ROOT, "data", "extracted.json")
    skip_path = os.path.join(ROOT, "data", "skipped.json")
    extracted, skipped = load_json(ext_path, {}), set(load_json(skip_path, []))
    new = [r for r in rows if r["shortCode"] not in extracted and r["shortCode"] not in skipped]
    print(f"{len(rows)} scraped, {len(new)} new reels to extract ({len(rows) - len(new)} already known)")
    cap_res, need_video = {}, []
    for i, r in enumerate(new, 1):
        sc = r["shortCode"]
        try:
            x = gemini_json(CAPTION_PROMPT.format(caption=r["caption"] or "(no caption)"), key, model)
        except Exception as e:
            print(f"  [{i}/{len(new)}] {sc} caption extraction failed ({e}); will retry next month")
            continue
        time.sleep(4)
        if x.get("near_karaikudi") is False:
            skipped.add(sc)
            print(f"  [{i}/{len(new)}] {sc} skipped (outside Karaikudi area)")
            continue
        e = to_entry(x, "caption")
        cap_res[sc] = e
        if (e[1] == NA or e[0] == NA or e[4] == NA) and r["videoUrl"]:
            need_video.append(sc)
        print(f"  [{i}/{len(new)}] {sc} {e[1]} | {e[0]} | {e[4]}")
    if need_video:
        step("3", f"video extraction for {len(need_video)} reels with missing location/price/type")
        import phase2_video
        work = os.path.join(ROOT, "data", "video_work")
        phase2_video.main(work, need_video)
        vids = load_json(os.path.join(work, "video_extractions.json"), {})
        for sc in need_video:
            v = vids.get(sc)
            if v and "error" not in v:
                cap_res[sc] = merge(cap_res[sc], to_entry(v, "video"))
            else:
                print(f"  {sc}: video step failed or link expired, keeping caption-only result")
    kept = 0
    for sc, e in cap_res.items():
        if e[1] in (NA, "Not a listing"):  # still not recognisable as a property listing
            skipped.add(sc)
        else:
            extracted[sc] = e
            kept += 1
    save_json(ext_path, extracted)
    save_json(skip_path, sorted(skipped))
    print(f"Kept {kept} new listings, {len(cap_res) - kept} dropped as non-listings")


def run_py(script):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script)], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print(r.stdout.strip())
    if r.returncode:
        print(r.stderr.strip())
        raise SystemExit(f"{script} failed")
    return r.stdout.strip()


# ---------- main ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=25, help="results per search phrase")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resume", action="store_true",
                    help="skip Apify (no spend): re-run extraction + build on the newest saved Phase 1 file")
    a = ap.parse_args()

    token, gkey = env("APIFY_TOKEN"), env("GEMINI_API_KEY")
    model = env("GEMINI_MODEL", "gemini-3.5-flash")
    if not token:
        raise SystemExit("APIFY_TOKEN missing in .env (Apify Console > Settings > API & Integrations)")
    if not gkey:
        raise SystemExit("GEMINI_API_KEY missing in .env")

    if a.resume:
        newest = sorted(glob.glob(os.path.join(ROOT, "outputs", "phase1", "*.csv")), key=os.path.getmtime)[-1]
        print("Resuming from", newest, "(no Apify spend)")
        rows = list(csv.DictReader(open(newest, encoding="utf-8-sig")))
        step(2, "extract property details from captions (Gemini)")
        extract(rows, gkey, model)
        step(4, "build Phase 2 sheet")
        run_py("phase2_build.py")
        step(5, "build Phase 3 DM leads")
        run_py("phase3_dm.py")
        leads = sorted(glob.glob(os.path.join(ROOT, "outputs", "phase3", "karaikudi-realtor-leads-*.csv")))[-1]
        print("\nDONE. Open this file:", leads)
        return

    n = len(PHRASES) * a.limit
    est = n * COST_PER_RESULT
    cap_usd = est * 1.25
    print("Apify account check")
    try:
        cap, used, ends = apify_balance(token)
        if cap is not None and used is not None:
            print(f"  Monthly usage limit : ${cap:.2f}")
            print(f"  Used this cycle     : ${used:.2f}")
            print(f"  Remaining           : ${cap - used:.2f}" + (f"   (cycle resets {ends[:10]})" if ends else ""))
        else:
            print("  (could not read balance fields)")
    except Exception as e:
        print("  could not fetch balance:", e)
    print(f"\nPlanned run: {len(PHRASES)} phrases x {a.limit} = {n} results")
    print(f"  Estimated cost : ~${est:.2f}  (hard cap set at ${cap_usd:.2f})")
    print("  Gemini (captions + a few videos) uses your Gemini key, free tier normally")
    if a.dry_run:
        return
    if input("\nApprove this spend and run everything? [y/N] ").strip().lower() != "y":
        raise SystemExit("Cancelled. Nothing was spent.")

    step(1, "scrape Instagram via Apify")
    rows = save_phase1(scrape(token, a.limit, cap_usd))
    step(2, "extract property details from captions (Gemini)")
    extract(rows, gkey, model)
    step(4, "build Phase 2 sheet")
    run_py("phase2_build.py")
    step(5, "build Phase 3 DM leads")
    run_py("phase3_dm.py")
    leads = sorted(glob.glob(os.path.join(ROOT, "outputs", "phase3", "karaikudi-realtor-leads-*.csv")))[-1]
    print("\nDONE. Open this file, send your DMs, then mark them sent:")
    print("  ", leads)
    print("   python scripts/phase3_dm.py --sent <username> [<username> ...]")


if __name__ == "__main__":
    main()
