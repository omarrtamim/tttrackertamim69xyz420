"""Outside data: Meta ads (SerpApi), traffic (Similarweb), followers (Apify).

Each one is optional and switches on when its key is set as an environment
variable (a GitHub Actions secret): SERPAPI_KEY, SIMILARWEB_KEY, APIFY_TOKEN.
"""
import datetime as dt
import os
from urllib.parse import urlparse

import requests


# ---------- Meta Ad Library (via SerpApi) ----------

def fetch_ads(page_id="", keyword="", country="EG", max_pages=5, key=None, get=requests.get):
    key = key or os.getenv("SERPAPI_KEY")
    if not key or not (page_id or keyword):
        return None
    params = {"engine": "meta_ad_library", "api_key": key, "country": country,
              "active_status": "all", "ad_type": "all"}
    if page_id:
        params["page_id"] = page_id
    if keyword:
        params["q"] = keyword
    ads = []
    for _ in range(max_pages):
        r = get("https://serpapi.com/search", params=params, timeout=60)
        r.raise_for_status()
        data = r.json()
        for a in data.get("ads", []):
            links = [a.get("link")] + [c.get("link") for c in a.get("cards") or []]
            ads.append({
                "id": str(a.get("ad_archive_id")),
                "page_name": a.get("page_name"),
                "active": bool(a.get("is_active")),
                "start": _date(a.get("start_date")),
                "end": _date(a.get("end_date")),
                "copies": int(a.get("collation_count") or 1),
                "group": str(a.get("collation_id") or a.get("ad_archive_id")),
                "title": a.get("title"),
                "body": (a.get("body") or "")[:300],
                "links": [l for l in links if l],
                "format": a.get("display_format"),
                "platforms": a.get("publisher_platforms"),
                "url": a.get("details_link"),
            })
        token = (data.get("serpapi_pagination") or {}).get("next_page_token")
        if not token:
            break
        params["next_page_token"] = token
    return ads


def _date(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return dt.datetime.utcfromtimestamp(v).date().isoformat()
    s = str(v)
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%d %b %Y", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return dt.datetime.strptime(s[:25], fmt).date().isoformat()
        except ValueError:
            pass
    return s[:10]


# ---------- Traffic (Similarweb) ----------

def fetch_visits(url, key=None, get=requests.get):
    """Last full month's visits, or None."""
    key = key or os.getenv("SIMILARWEB_KEY")
    if not key:
        return None
    domain = urlparse(url).netloc.replace("www.", "")
    today = dt.date.today().replace(day=1)
    last = today - dt.timedelta(days=1)
    month = last.strftime("%Y-%m")
    r = get(f"https://api.similarweb.com/v1/website/{domain}/total-traffic-and-engagement/visits",
            params={"api_key": key, "start_date": month, "end_date": month, "country": "world",
                    "granularity": "monthly", "main_domain_only": "false"}, timeout=60)
    if r.status_code != 200:
        return None
    visits = r.json().get("visits") or []
    return visits[-1].get("visits") if visits else None


# ---------- Followers (Apify) ----------

def _apify(actor, payload, token, post=requests.post):
    r = post(f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
             params={"token": token}, json=payload, timeout=300)
    r.raise_for_status()
    return r.json()


def fetch_followers(instagram="", tiktok="", token=None, post=requests.post):
    token = token or os.getenv("APIFY_TOKEN")
    out = {"instagram": None, "tiktok": None}
    if not token:
        return out
    if instagram:
        try:
            items = _apify("apify~instagram-profile-scraper", {"usernames": [instagram]}, token, post)
            out["instagram"] = items[0].get("followersCount") if items else None
        except Exception:
            pass
    if tiktok:
        try:
            items = _apify("clockworks~tiktok-profile-scraper",
                           {"profiles": [tiktok], "resultsPerPage": 1}, token, post)
            if items:
                out["tiktok"] = (items[0].get("authorMeta") or {}).get("fans")
        except Exception:
            pass
    return out
