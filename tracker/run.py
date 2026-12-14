"""Daily run: snapshot every competitor, then rebuild docs/data.json for the dashboard.
Stock, catalog, store setup and ads are checked every day; traffic and followers on
Mondays (set weekly_day in config.yaml to change the day, 0 = Monday).

    python -m tracker.run            # scrape + rebuild
    python -m tracker.run --weekly   # also check traffic and followers today
    python -m tracker.run --rebuild  # rebuild dashboard data from saved snapshots only
"""
import datetime as dt
import glob
import json
import os
import sys
import traceback

import yaml

from . import shopify, sources
from .analyze import analyze_competitor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP_DIR = os.path.join(ROOT, "data", "snapshots")
OUT = os.path.join(ROOT, "docs", "data.json")


def load_config():
    with open(os.path.join(ROOT, "config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    comp_file = os.path.join(ROOT, "competitors.json")
    if os.path.exists(comp_file):
        with open(comp_file, encoding="utf-8") as f:
            cfg["competitors"] = [c for c in json.load(f) if c.get("name") and c.get("url")]
    cfg.setdefault("competitors", [])
    return cfg


def snapshot_competitor(c, cfg, date, weekly_day=True):
    snap = {"name": c["name"], "url": c["url"].rstrip("/"), "date": date}
    log = lambda m: print(f"  [{c['name']}] {m}", flush=True)
    try:
        snap["products"] = shopify.fetch_products(c["url"])
        log(f"{len(snap['products'])} products")
    except Exception as e:
        snap["products"], snap["error"] = [], str(e)
        log(f"catalog failed: {e}")
    sc = cfg.get("stock_check") or {}
    if sc.get("enabled", True) and snap["products"]:
        snap["stock"] = shopify.fetch_stock(c["url"], snap["products"],
                                            sc.get("max_variants_per_store", 300), sc.get("delay_seconds", 1.0))
        known = sum(1 for v in snap["stock"].values() if v is not None)
        log(f"stock known for {known}/{len(snap['stock'])} variants")
    try:
        snap["setup"] = shopify.fetch_setup(c["url"])
    except Exception as e:
        snap["setup"] = {}
        log(f"setup failed: {e}")
    try:
        snap["ads"] = sources.fetch_ads(c.get("facebook_page_id", ""), c.get("ads_keyword", ""),
                                        cfg.get("ads_country", "EG"))
        if snap["ads"] is not None:
            log(f"{len(snap['ads'])} ads")
    except Exception as e:
        snap["ads"] = None
        log(f"ads failed: {e}")
    # Traffic and followers: once a week (Mondays), or on the very first run
    if weekly_day:
        try:
            snap["visits"] = sources.fetch_visits(c["url"]) or c.get("monthly_visits")
        except Exception:
            snap["visits"] = c.get("monthly_visits")
        snap["followers"] = sources.fetch_followers(c.get("instagram", ""), c.get("tiktok", ""))
        log("weekly: traffic and followers checked")
    else:
        snap["visits"], snap["followers"] = None, {}
    return snap


def load_history():
    """{competitor name: [snapshots oldest first]}"""
    hist = {}
    for path in sorted(glob.glob(os.path.join(SNAP_DIR, "*.json"))):
        with open(path, encoding="utf-8") as f:
            week = json.load(f)
        for snap in week["competitors"]:
            hist.setdefault(snap["name"], []).append(snap)
    return hist


def rebuild(cfg):
    hist = load_history()
    names = [c["name"] for c in cfg["competitors"]]
    comps = [analyze_competitor(hist[n], cfg.get("conversion_rates", [0.01, 0.02, 0.03]))
             for n in names if n in hist]
    data = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "currency": cfg.get("currency", "EGP"),
            "conversion_rates": cfg.get("conversion_rates", [0.01, 0.02, 0.03]),
            "competitors": comps}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    print(f"Dashboard data written: {OUT} ({len(comps)} competitors)")


def main():
    cfg = load_config()
    if "--rebuild" not in sys.argv:
        date = dt.date.today().isoformat()
        print(f"Snapshot {date}")
        first_run = not glob.glob(os.path.join(SNAP_DIR, "*.json"))
        weekly = (dt.date.today().weekday() == int(cfg.get("weekly_day", 0))) or first_run or "--weekly" in sys.argv
        snaps = []
        for c in cfg["competitors"]:
            try:
                snaps.append(snapshot_competitor(c, cfg, date, weekly))
            except Exception:
                traceback.print_exc()
        os.makedirs(SNAP_DIR, exist_ok=True)
        with open(os.path.join(SNAP_DIR, f"{date}.json"), "w", encoding="utf-8") as f:
            json.dump({"date": date, "competitors": snaps}, f, ensure_ascii=False)
    rebuild(cfg)


if __name__ == "__main__":
    main()
