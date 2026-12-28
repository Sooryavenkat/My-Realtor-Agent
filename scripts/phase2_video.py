"""Phase 2 audio/video step: extract property details from Reels with Gemini.

Usage: python phase2_video.py <work_dir> <short_code> [<short_code> ...]
The model comes from GEMINI_MODEL in ../.env (default gemini-3.5-flash).

Reads videoUrl/caption from the Phase 1 CSVs, downloads each clip into
<work_dir>/tmp, sends it to Gemini, writes <work_dir>/video_extractions.json,
and deletes the clip. Stops at the first rate-limit (HTTP 429) response.
The API key is read from ../.env and never printed.
"""
import csv, glob, json, os, re, sys, time, urllib.request, urllib.error

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
API = "https://generativelanguage.googleapis.com"
PROMPT = """You are extracting land/property listing details from an Instagram Reel (Tamil Nadu, India).
Listen to the audio (often Tamil) and read any on-screen text. Translate everything to English.
Reel caption for context:
---
{caption}
---
Return ONLY JSON with these keys (use null when not stated; do not guess):
{{"transcript_english": "short English summary of what is said",
 "onscreen_text": "text shown on screen, in English",
 "location": "most exact place stated (village/area/town, district)",
 "land_type": "Farmland | Commercial land | House/Villa | Residential plot | Not a listing",
 "farmland_subtype": "barren/thari nilam | coconut | paddy/rice | other crops (name) | null",
 "land_size": "number with unit (acres/cents/sq ft) or null",
 "price": "number as stated in rupees, e.g. 1200000, or 'DM for Price' if told to call/DM/comment, or null",
 "price_unit": "total | per cent | per acre | null",
 "phone_number": "digits if spoken or shown, else null",
 "distance_from_karaikudi": "as stated, e.g. '14 km', else null",
 "other_details": "water, electricity, road, documents, facing, landmarks, etc."}}"""


def key():
    for line in open(os.path.join(ROOT, ".env"), encoding="utf-8"):
        m = re.match(r"\s*GEMINI_API_KEY\s*=\s*(.*?)\s*$", line)
        if m:
            return m.group(1).strip("\"'")
    raise SystemExit("GEMINI_API_KEY not set in .env")


def model_name():
    for line in open(os.path.join(ROOT, ".env"), encoding="utf-8"):
        m = re.match(r"\s*GEMINI_MODEL\s*=\s*(.*?)\s*$", line)
        if m and m.group(1):
            return m.group(1).strip("\"'")
    return "gemini-3.5-flash"


def rows():
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "phase1", "*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            if r["shortCode"]:
                out[r["shortCode"]] = r
    return out


def call(url, k, data=None, headers=None, method=None):
    h = {"x-goog-api-key": k}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    return urllib.request.urlopen(req, timeout=300)


def upload(path, k):
    size = os.path.getsize(path)
    r = call(API + "/upload/v1beta/files", k,
             data=json.dumps({"file": {"display_name": os.path.basename(path)}}).encode(),
             headers={"X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                      "X-Goog-Upload-Header-Content-Length": str(size),
                      "X-Goog-Upload-Header-Content-Type": "video/mp4",
                      "Content-Type": "application/json"})
    up = r.headers["x-goog-upload-url"]
    r = call(up, k, data=open(path, "rb").read(),
             headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize",
                      "Content-Length": str(size)})
    f = json.load(r)["file"]
    for _ in range(60):
        if f.get("state") == "ACTIVE":
            return f
        time.sleep(3)
        f = json.load(call(API + "/v1beta/" + f["name"], k))
    raise RuntimeError("file did not become ACTIVE")


def main(work=None, ids=None):
    if work is None:
        work, ids = sys.argv[1], sys.argv[2:]
    model = model_name()
    k = key()
    tmp = os.path.join(work, "tmp")
    os.makedirs(tmp, exist_ok=True)
    res_path = os.path.join(work, "video_extractions.json")
    results = json.load(open(res_path, encoding="utf-8")) if os.path.exists(res_path) else {}
    data = rows()
    for sc in ids:
        if sc in results and "error" not in results[sc]:
            continue
        r = data[sc]
        mp4 = os.path.join(tmp, sc + ".mp4")
        file_name = None
        try:
            req = urllib.request.Request(r["videoUrl"], headers={"User-Agent": "Mozilla/5.0"})
            open(mp4, "wb").write(urllib.request.urlopen(req, timeout=120).read())
            f = upload(mp4, k)
            file_name = f["name"]
            body = {"contents": [{"parts": [
                {"file_data": {"mime_type": "video/mp4", "file_uri": f["uri"]}},
                {"text": PROMPT.format(caption=r["caption"])}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
            resp = json.load(call(f"{API}/v1beta/models/{model}:generateContent", k,
                                  data=json.dumps(body).encode(),
                                  headers={"Content-Type": "application/json"}))
            text = resp["candidates"][0]["content"]["parts"][0]["text"]
            results[sc] = json.loads(text)
            print(sc, "ok")
        except urllib.error.HTTPError as e:
            msg = e.read()[:300].decode("utf-8", "replace")
            results[sc] = {"error": f"HTTP {e.code}"}
            print(sc, "HTTP", e.code, msg if e.code != 403 else "")
            if e.code == 429:
                json.dump(results, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                print("rate limit reached; stopping")
                break
        except Exception as e:  # keep going on other rows
            results[sc] = {"error": type(e).__name__ + ": " + str(e)[:200]}
            print(sc, "failed", results[sc]["error"])
        finally:
            if os.path.exists(mp4):
                os.remove(mp4)
            if file_name:
                try:
                    call(API + "/v1beta/" + file_name, k, method="DELETE")
                except Exception:
                    pass
        json.dump(results, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        time.sleep(8)


if __name__ == "__main__":
    main()
