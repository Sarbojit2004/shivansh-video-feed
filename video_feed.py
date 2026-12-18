"""
Shivansh Electronics - YouTube -> website video feed.

Reads the channel's public RSS feed (the 15 newest uploads, videos and Shorts), adds durations from the official
YouTube Data API when a key is set, finds the shivanshelectronics.in links in the
description, and writes one Shopify metaobject of type `se_video` per video (handle stays fixed once made).
The theme renders the feed page /pages/videos, the watch pages /pages/videos/<handle>, the VideoObject
structured data and the small homepage notice from these entries, server-side.

Only official YouTube sources are read: the RSS feed, and, when the optional secret YT_API_KEY is set, the
YouTube Data API v3 for durations (1 quota unit per video; the free daily quota is 10,000). Without the key the
duration is simply left out. Shopify access uses a Dev Dashboard app installed on the store, through the
client-credentials grant (secrets SHOPIFY_CLIENT_ID / SHOPIFY_CLIENT_SECRET).

Usage:
  python video_feed.py                 # RSS -> Shopify (what the scheduled job runs)
  python video_feed.py --ids ids.txt   # backfill: these video IDs (one per line, optional "<id> short|video")
  python video_feed.py --export out.json [--ids ids.txt]   # build entries only, write JSON, no Shopify calls
"""
import argparse, html, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "UCeKR41ugrfdbxmMDlr2TCJA")
SHOP = os.environ.get("SHOPIFY_SHOP", "shivansh-elec")          # <shop>.myshopify.com
SITE = "https://shivanshelectronics.in"
API_VERSION = "2026-01"
TYPE = "se_video"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}


def get(url, tries=4, headers=None, method="GET"):
    h = {"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"}
    h.update(headers or {})
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.geturl(), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, url, ""
            last = e
        except Exception as e:  # network blips: YouTube RSS is known to fail now and then
            last = e
        time.sleep(4 * (i + 1))
    raise RuntimeError(f"GET failed {url}: {last}")


# ---------------------------------------------------------------- YouTube
def read_rss():
    # YouTube's RSS feed answers 404 now and then for a few minutes (4 runs failed on it, 15-16 Nov 2026):
    # try again with pauses, and if it still fails skip this run without an error (the next run catches up).
    for i in range(5):
        st, _, body = get(f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}")
        if st == 200 and "<feed" in body:
            break
        print(f"RSS status {st}, retrying ({i + 1}/5)")
        time.sleep(30)
    else:
        print("RSS unavailable right now; nothing changed. The next run will pick up new videos.")
        sys.exit(0)
    root = ET.fromstring(body)
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", namespaces=NS)
        link = e.find("a:link", NS).get("href", "")
        g = e.find("m:group", NS)
        thumb = g.find("m:thumbnail", NS)
        out.append({
            "video_id": vid,
            "title": e.findtext("a:title", namespaces=NS) or "",
            "description": (g.findtext("m:description", namespaces=NS) or ""),
            "published_at": e.findtext("a:published", namespaces=NS),
            "kind": "short" if "/shorts/" in link else "video",
            "thumbnail_url": thumb.get("url") if thumb is not None else "",
        })
    return out


def api_details(vid):
    """Official YouTube Data API v3 (only when the secret YT_API_KEY is set): duration, title, description, upload time.
    The job never reads youtube.com pages directly (YouTube's terms forbid automated access to the site itself)."""
    key = os.environ.get("YT_API_KEY")
    if not key:
        return {}
    st, _, body = get("https://www.googleapis.com/youtube/v3/videos?part=contentDetails,snippet&id="
                      + urllib.parse.quote(vid) + "&key=" + urllib.parse.quote(key))
    items = (json.loads(body or "{}").get("items") or []) if st == 200 else []
    if not items:
        return {}
    it = items[0]
    d = {"title": it["snippet"].get("title", ""), "description": it["snippet"].get("description", ""),
         "published_at": it["snippet"].get("publishedAt", "")}
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", it["contentDetails"].get("duration", ""))
    if m:
        dd, h, mi, sec = (int(x or 0) for x in m.groups())
        d["duration_seconds"] = dd * 86400 + h * 3600 + mi * 60 + sec
    return d


# ---------------------------------------------------------------- building an entry
URL_RE = re.compile(r"https?://(?:www\.)?shivanshelectronics\.in(/[^\s<>\"')\]]*)?", re.I)
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍←-⇿⬀-⯿]")


def clean_label(s):
    s = EMOJI_RE.sub("", s)
    s = s.split(" • ")[0].split(" | ")[0]
    s = re.sub(r"\s+", " ", s).strip(" :-–—•|")
    return s[:80]


def find_links(desc):
    links, seen = [], set()
    lines = desc.splitlines()
    for n, line in enumerate(lines):
        for m in URL_RE.finditer(line):
            path = (m.group(1) or "/").rstrip(".,;:!")
            path = urllib.parse.urlsplit(path).path or "/"
            if path in seen:
                continue
            seen.add(path)
            before = line[:m.start()].strip()
            label = clean_label(before) if clean_label(before) else ""
            if not label and n > 0:
                label = clean_label(lines[n - 1])
            if path.startswith("/products/"):
                t = "p"
            elif path.startswith("/collections/"):
                t = "c"
            else:
                t = "o"
            links.append({"t": t, "path": path, "label": label})
    return links


_product_cache = {}


def resolve_product(path):
    """Storefront .js lookup (follows the 301s of renamed handles) -> (gid, handle, title) or None."""
    handle = path.split("/")[2] if len(path.split("/")) > 2 else ""
    if not handle:
        return None
    if handle in _product_cache:
        return _product_cache[handle]
    res = None
    try:
        time.sleep(0.6)  # the storefront answers 429 to quick bursts
        st, final, body = get(f"{SITE}/products/{handle}.js", tries=6)
        if st == 200 and body.strip().startswith("{"):
            p = json.loads(body)
            res = (f"gid://shopify/Product/{p['id']}", p["handle"], p["title"])
    except Exception:
        res = None
    _product_cache[handle] = res
    return res


def summary_of(title, desc):
    for line in desc.splitlines():
        s = re.sub(r"\s+", " ", EMOJI_RE.sub("", line)).strip(" •-|")
        if len(s) >= 25 and "http" not in s and not s.startswith("#"):
            s = s.replace(" • ", " - ")
            return (s[:152] + "...") if len(s) > 155 else s
    return f"{title} - video from Shivansh Electronics."[:155]


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    if len(s) > 55:
        s = s[:56].rsplit("-", 1)[0]
    return s.rstrip("-")


def iso_duration(sec):
    if not sec:
        return ""
    h, r = divmod(int(sec), 3600)
    m, s = divmod(r, 60)
    return "PT" + (f"{h}H" if h else "") + (f"{m}M" if m else "") + f"{s}S"


def list_uploads():
    """All uploads of the channel through the official Data API (uploads playlist UU...). Needs YT_API_KEY."""
    key = os.environ.get("YT_API_KEY")
    if not key:
        sys.exit("--backfill needs the YT_API_KEY secret (YouTube Data API v3 key)")
    pl, tok, ids = "UU" + CHANNEL_ID[2:], "", []
    while True:
        st, _, body = get("https://www.googleapis.com/youtube/v3/playlistItems?part=contentDetails&maxResults=50&playlistId="
                          + pl + "&key=" + urllib.parse.quote(key) + (f"&pageToken={tok}" if tok else ""))
        j = json.loads(body or "{}")
        ids += [it["contentDetails"]["videoId"] for it in j.get("items", [])]
        tok = j.get("nextPageToken")
        if not tok:
            return ids


def to_utc(ts):
    """'2026-11-10T21:41:08-08:00' -> '2026-11-11T05:41:08Z'"""
    from datetime import datetime, timezone
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return ts


_BRAND_CACHE = {}


def _norm(t):
    t = unicodedata.normalize("NFKD", t or "")
    return " " + re.sub(r"[^A-Z0-9]+", " ", t.upper()).strip() + " "


def _site_json(url):
    """Public storefront JSON (collections, products). Plain client name; waits and retries on 429 (rate limit)."""
    for i in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "shivansh-video-feed/1.0", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            wait = int(e.headers.get("Retry-After") or 0) or 5 * (i + 1)
        except Exception:
            wait = 5 * (i + 1)
        time.sleep(min(wait, 60))
    return None


def _brand_handles():
    """Words that have a /collections/brands-<word> page on the store (read once per run)."""
    if "__brands" not in _BRAND_CACHE:
        hs, page = set(), 1
        while page < 20:
            d = _site_json(f"{SITE}/collections.json?limit=250&page={page}")
            items = (d or {}).get("collections", [])
            hs |= {c["handle"][7:] for c in items if c["handle"].startswith("brands-")}
            if len(items) < 250:
                break
            page += 1
        _BRAND_CACHE["__brands"] = hs
    return _BRAND_CACHE["__brands"]


def _brand_products(word):
    """Active products of the store brand whose collection is /collections/brands-<word> (public storefront JSON)."""
    if word not in _brand_handles():
        return []
    if word in _BRAND_CACHE:
        return _BRAND_CACHE[word]
    out, page = [], 1
    while page < 10:
        d = _site_json(f"{SITE}/collections/brands-{word}/products.json?limit=250&page={page}")
        if d is None:
            raise RuntimeError(f"store busy, could not read brand {word}")  # never save a partial match
        items = d.get("products", [])
        out += [{"id": f"gid://shopify/Product/{x['id']}", "title": x["title"]} for x in items]
        if len(items) < 250:
            break
        page += 1
        time.sleep(0.6)
    _BRAND_CACHE[word] = out
    return out


def _overrides():
    """overrides.json: hand-checked per-video settings, e.g. {"<video_id>": {"brands": ["telefunken"]}}."""
    try:
        return json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides.json"), encoding="utf-8"))
    except FileNotFoundError:
        return {}


def featured_brands(e):
    """Store brands the video is ABOUT (owner rule 2026-11-18): brands named in the video title, or the hand-checked
    list in overrides.json. Brands that only appear in the description (\"also available\" lines, hashtags, footer
    text) never count."""
    ov = _overrides().get(e.get("video_id") or "", {})
    if "brands" in ov:
        return list(ov["brands"])
    ttl = _norm(e.get("title", ""))
    return [b for b in sorted(_brand_handles(), key=len, reverse=True) if _norm(b.replace("-", " ")) in ttl]


def keep_featured(links, e):
    """Drop description links to OTHER brands: brand pages (/collections/brands-x...) and products (/products/x-...)
    of brands the video does not feature. Category and other links stay."""
    fb = featured_brands(e)
    out = []
    for l in links:
        path = l.get("path", "")
        m = re.match(r"/collections/brands-([^/]+)", path)
        if m and m.group(1) not in fb:
            continue
        if l["t"] == "p" and not any(path.startswith(f"/products/{b}-") for b in fb):
            continue
        out.append(l)
    return out


def named_products(title, desc, limit=16):
    """Products a video NAMES, for a new video whose description has no product links (2026-11-18, owner: no loose
    matches). Rules: the brand must be named in the video title; a product counts only when its full model name
    (product title minus the brand) appears as whole words in the title or description, and that model contains a
    digit or has 3+ words (so a series or brand name alone never pulls in models). A shorter model that only appears
    inside a longer named model (TLM 103 inside "TLM 103 Studio Set") is not added on its own. When the title lists
    models, only models named in the title count (a 2-word model like "MA-D" is accepted there). When nothing is named
    exactly, the list stays empty."""
    text = _norm(title + " " + desc)
    ttl = _norm(title)
    words = sorted({w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9&-]{2,}", title)})
    found = []
    for w in words:
        for p in _brand_products(w):
            parts = p["title"].split(" ", 1)
            if len(parts) < 2 or _norm(parts[0]).strip() != _norm(w).strip():
                continue
            model = _norm(parts[1])
            toks = model.split()
            k = next((i for i, t in enumerate(toks) if re.search(r"\d", t)), len(toks) - 1)
            code = " " + " ".join(toks[:k + 1]) + " "
            if re.search(r" (SET|PAIR|KIT|BUNDLE|SYSTEM) ", model) and not re.search(r" (SETS?|PAIRS?|KITS?|BUNDLES?|SYSTEMS?) ", ttl):
                continue
            in_title = model in ttl or code in ttl
            if len(model.strip()) < 3 or not (re.search(r"\d", model) or len(model.split()) >= 3 or (in_title and len(model.split()) >= 2)):
                continue
            if model in text and p["id"] not in [f["id"] for f in found]:
                found.append({**p, "model": model, "pos": text.find(model), "title": p["title"], "t": in_title})
    # When the title lists models, only those count: descriptions also name models in passing
    # ("similar to the legendary C12", "EA 4 shock mount in the box").
    if any(f["t"] for f in found):
        found = [f for f in found if f["t"]]
    keep = []
    for f in found:
        rest = text
        for g in found:
            if g is not f and len(g["model"]) > len(f["model"]) and f["model"] in g["model"]:
                rest = rest.replace(g["model"], " ")
        if f["model"] in rest:
            keep.append(f)
    keep.sort(key=lambda f: f["pos"])
    return [f["id"] for f in keep[:limit]], [f["title"] for f in keep[:limit]]


def build_entry(base):
    e = dict(base)
    if True:
        try:
            w = api_details(e["video_id"])
        except Exception as ex:
            print("  YouTube API failed", e["video_id"], ex)
            w = {}
        for k, v in w.items():
            if k in ("title", "description") and e.get(k):
                continue  # RSS text wins (same text, no truncation)
            if k == "published_at" and e.get("published_at"):
                continue
            e[k] = v
    if not e.get("kind"):
        # RSS marks Shorts (/shorts/ link). For backfilled IDs the API has no Shorts flag: this channel's Shorts are
        # all 3 minutes or less and its full videos are longer, so length decides.
        e["kind"] = "short" if 0 < int(e.get("duration_seconds") or 0) <= 180 else "video"
    desc = e.get("description", "")
    links = keep_featured(find_links(desc), e)
    prods = []
    for l in links:
        if l["t"] == "p":
            r = resolve_product(l["path"])
            if r:
                l["path"] = "/products/" + r[1]
                l["title"] = r[2]
                if r[0] not in prods:
                    prods.append(r[0])
    e["links"] = links
    e["products"] = prods[:30]
    e["summary"] = summary_of(e.get("title", ""), desc)
    e["published_at"] = to_utc(e.get("published_at") or "")
    e["duration"] = iso_duration(e.get("duration_seconds"))
    e["thumbnail_url"] = e.get("thumbnail_url") or f"https://i.ytimg.com/vi/{e['video_id']}/hqdefault.jpg"
    e["thumbnail_url"] = re.sub(r"https://i\d\.ytimg\.com", "https://i.ytimg.com", e["thumbnail_url"])
    e["handle"] = (slug(e.get("title", "")) + "-" + e["video_id"].lower()).strip("-")
    return e


def fields_of(e):
    # "featured_products" is sent only when a video is first created (strict named-model match, see main).
    # Later runs never send it, and metaobjectUpsert leaves fields it is not given untouched, so hand picks stay.
    f = [
        ("video_id", e["video_id"]), ("title", e.get("title", "")[:255]), ("summary", e.get("summary", "")),
        ("description", e.get("description", "")), ("published_at", e.get("published_at", "")),
        ("kind", e.get("kind", "video")), ("duration", e.get("duration", "")),
        ("thumbnail_url", e.get("thumbnail_url", "")),
        ("links", json.dumps(e.get("links", []), ensure_ascii=False)),
        ("products", json.dumps(e.get("products", []))),
    ]
    if e.get("featured_products"):  # only set for a newly created video (see main); existing picks are never sent
        f.append(("featured_products", json.dumps(e["featured_products"])))
    if e.get("duration_seconds"):
        f.append(("duration_seconds", str(e["duration_seconds"])))
    return [{"key": k, "value": v} for k, v in f if v not in ("", None)]


# ---------------------------------------------------------------- Shopify
class Shopify:
    def __init__(self):
        cid, sec = os.environ.get("SHOPIFY_CLIENT_ID"), os.environ.get("SHOPIFY_CLIENT_SECRET")
        tok = os.environ.get("SHOPIFY_ACCESS_TOKEN")
        if not tok:
            if not (cid and sec):
                sys.exit("Missing SHOPIFY_CLIENT_ID / SHOPIFY_CLIENT_SECRET")
            data = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid, "client_secret": sec}).encode()
            req = urllib.request.Request(f"https://{SHOP}.myshopify.com/admin/oauth/access_token", data=data,
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=30) as r:
                tok = json.loads(r.read())["access_token"]
        self.tok = tok

    def gq(self, q, v=None):
        for i in range(5):
            req = urllib.request.Request(f"https://{SHOP}.myshopify.com/admin/api/{API_VERSION}/graphql.json",
                                         data=json.dumps({"query": q, "variables": v or {}}).encode(),
                                         headers={"Content-Type": "application/json", "X-Shopify-Access-Token": self.tok})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    j = json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503) and i < 4:
                    time.sleep(2 * (i + 1)); continue
                raise
            if j.get("errors") and any("THROTTLED" in json.dumps(x) for x in j["errors"]) and i < 4:
                time.sleep(3); continue
            if j.get("errors"):
                raise RuntimeError(json.dumps(j["errors"])[:800])
            return j["data"]

    def existing(self):
        out, after = {}, None
        while True:
            d = self.gq("""query($a:String){metaobjects(type:"se_video",first:250,after:$a){
              pageInfo{hasNextPage endCursor} nodes{handle fields{key value}}}}""", {"a": after})
            for n in d["metaobjects"]["nodes"]:
                f = {x["key"]: x["value"] for x in n["fields"]}
                out[f.get("video_id")] = {"handle": n["handle"], **f}
            pi = d["metaobjects"]["pageInfo"]
            if not pi["hasNextPage"]:
                return out
            after = pi["endCursor"]

    def write_index(self, have):
        """se_video_index/main.order = all handles, newest first (Liquid lists metaobjects by handle, not by date)."""
        order = _index_order(have)
        d = self.gq("""{metaobjectByHandle(handle:{type:"se_video_index",handle:"main"}){fields{key value}}}""")
        cur = None
        if d.get("metaobjectByHandle"):
            cur = {f["key"]: f["value"] for f in d["metaobjectByHandle"]["fields"]}.get("order")
        if cur and json.loads(cur) == order:
            print("index unchanged"); return
        from datetime import datetime, timezone
        d = self.gq("""mutation($h:MetaobjectHandleInput!,$m:MetaobjectUpsertInput!){metaobjectUpsert(handle:$h,metaobject:$m){
            userErrors{field message}}}""", {"h": {"type": "se_video_index", "handle": "main"}, "m": {"fields": [
            {"key": "order", "value": json.dumps(order)},
            {"key": "updated", "value": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}]}})
        if d["metaobjectUpsert"]["userErrors"]:
            raise RuntimeError(d["metaobjectUpsert"]["userErrors"])
        print(f"index written: {len(order)} handles")

    def upsert(self, handle, fields):
        d = self.gq("""mutation($h:MetaobjectHandleInput!,$m:MetaobjectUpsertInput!){metaobjectUpsert(handle:$h,metaobject:$m){
            metaobject{handle} userErrors{field message code}}}""",
                    {"h": {"type": TYPE, "handle": handle},
                     "m": {"fields": fields, "capabilities": {"publishable": {"status": "ACTIVE"}}}})
        ue = d["metaobjectUpsert"]["userErrors"]
        if ue:
            raise RuntimeError(f"{handle}: {ue}")
        return d["metaobjectUpsert"]["metaobject"]["handle"]


def changed(old, e):
    """Re-write an existing entry only when what we show has changed (title/description/links) or data is missing."""
    if not old:
        return True
    for k in ("title", "description", "summary", "kind", "thumbnail_url"):
        if (old.get(k) or "") != (e.get(k) or ""):
            return True
    if e.get("duration") and not old.get("duration"):
        return True
    try:
        if json.loads(old.get("links") or "[]") != e.get("links"):
            return True
        if json.loads(old.get("products") or "[]") != e.get("products"):
            return True
    except Exception:
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", help="file of video IDs to (re)build instead of the RSS feed")
    ap.add_argument("--export", help="write the built entries to this JSON file; no Shopify calls")
    ap.add_argument("--backfill", action="store_true", help="every upload of the channel (needs YT_API_KEY)")
    ap.add_argument("--from-json", help="upsert entries from a JSON file made with --export")
    a = ap.parse_args()

    if a.from_json:
        entries = json.load(open(a.from_json, encoding="utf-8"))
    else:
        if a.backfill:
            bases = [{"video_id": i} for i in list_uploads()]
            print(f"backfill: {len(bases)} uploads")
        elif a.ids:
            bases = []
            for line in open(a.ids, encoding="utf-8"):
                p = line.split()
                if p:
                    bases.append({"video_id": p[0].split("v=")[-1], **({"kind": p[1]} if len(p) > 1 else {})})
        else:
            bases = read_rss()
            print(f"RSS: {len(bases)} items, newest {bases[0]['published_at'] if bases else '-'}")
        entries = []
        for b in bases:
            entries.append(build_entry(b))
            print(f"  built {b['video_id']} {entries[-1].get('kind')} {entries[-1].get('duration','')} {entries[-1].get('title','')[:60]}")

    if a.export:
        json.dump(entries, open(a.export, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"wrote {len(entries)} entries to {a.export}")
        return

    s = Shopify()
    have = s.existing()
    print(f"Shopify has {len(have)} se_video entries")
    new = upd = 0
    # oldest first, so a newly created batch keeps upload order in the admin
    for e in sorted(entries, key=lambda x: x.get("published_at") or ""):
        if _overrides().get(e["video_id"], {}).get("exclude"):  # removed from the website by the owner: never re-add
            print(f"  excluded {e['video_id']} (overrides.json)")
            continue
        old = have.get(e["video_id"])
        if old and not e.get("duration") and old.get("duration"):
            e["duration"], e["duration_seconds"] = old["duration"], int(old.get("duration_seconds") or 0) or None
        if not old and not e.get("products"):
            try:
                ids, names = named_products(e.get("title", ""), e.get("description", ""))
            except Exception as ex:  # store busy: add this video on the next run instead of without its products
                print(f"  skipped {e['video_id']} for now: {ex}")
                continue
            if ids:
                e["featured_products"] = ids
            print(f"  named products for {e['video_id']}: {'; '.join(names) or 'none (left empty)'}")
        if not changed(old, e):
            continue
        h = old["handle"] if old else e["handle"]
        s.upsert(h, fields_of(e))
        if old: upd += 1
        else: new += 1
        have[e["video_id"]] = {"handle": h, "published_at": e.get("published_at", "")}
        print(f"  {'updated' if old else 'created'} {h}")
    print(f"done: {new} new, {upd} updated, {len(entries) - new - upd} unchanged")
    s.write_index(have)


def _index_order(have):
    rows = [v for k, v in have.items() if k and not str(k).startswith("test")]
    rows.sort(key=lambda v: v.get("published_at") or "", reverse=True)
    return [v["handle"] for v in rows]


if __name__ == "__main__":
    main()
