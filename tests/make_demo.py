"""Build made-up demo data (fictional stores) so the dashboard has something to show."""
import datetime as dt
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tracker.analyze import analyze_competitor  # noqa: E402

random.seed(7)
DAYS = 49
start = dt.date(2026, 10, 26)  # a Monday

STORES = [
    ("Demo Store A (fictional)", "https://demo-a.example", 52000, 41000, 88000, [
        ("Hydra Glow Serum", 450, 0.9), ("Silk Night Pillowcase", 620, 0.5), ("Vitamin C Toner", 320, 0.7),
        ("Rose Lip Oil", 180, 0.35), ("Detox Clay Mask", 390, 0.2), ("Under-Eye Patches (30)", 260, 0.6),
        ("Scalp Massager", 150, 0.05), ("Bamboo Makeup Remover Pads", 120, 0.15)]),
    ("Demo Store B (fictional)", "https://demo-b.example", 31000, 12000, 56000, [
        ("Smart Posture Corrector", 699, 0.8), ("Mini Massage Gun", 1250, 0.6), ("Knee Support Sleeve", 349, 0.3),
        ("Foam Roller", 420, 0.1), ("Resistance Bands Set", 299, 0.45), ("Neck Pillow Memory Foam", 550, 0.25)]),
    ("Demo Store C (fictional)", "https://demo-c.example", 18000, 26000, 9000, [
        ("Kids Magnetic Tiles (64)", 1150, 0.55), ("Montessori Busy Board", 890, 0.4), ("Bath Toys Set", 260, 0.2),
        ("Night Light Projector", 480, 0.7), ("Silicone Plate", 210, 0.05)]),
]
APPS = ["Meta Pixel", "TikTok Pixel", "EasySell COD form", "Klaviyo", "WhatsApp button", "Judge.me reviews"]


def handle(t):
    return t.lower().replace(" ", "-").replace("(", "").replace(")", "")


history = {}
for si, (name, url, visits, ig, tt, items) in enumerate(STORES):
    snaps = []
    stock = {}
    ads_state = []
    vid = 1000 * (si + 1)
    catalog = []
    for title, price, pop in items:
        vid += 1
        catalog.append({"title": title, "price": price, "pop": pop, "vid": vid, "added": 0})
        stock[vid] = random.randint(80, 300)
    # a product launched in week 5 with ads
    launch = {"title": ["LED Mirror Light", "Ab Roller Wheel", "Sensory Play Dough Kit"][si],
              "price": [540, 380, 330][si], "pop": 0.65, "vid": vid + 1, "added": 5}
    for ad_i, c in enumerate(catalog[:4]):
        ads_state.append({"id": f"{si}{ad_i}001", "product": c, "start_week": random.randint(-40, 10),
                          "stop_week": None if ad_i < 3 else 18, "copies": [5, 2, 1, 1][ad_i]})
    ads_state.append({"id": f"{si}9001", "product": catalog[-1], "start_week": 22, "stop_week": 27, "copies": 1})
    for w in range(DAYS):
        day = start + dt.timedelta(days=w)
        date = day.isoformat()
        if w == 30:
            catalog.append(launch)
            stock[launch["vid"]] = 150
            ads_state.append({"id": f"{si}5001", "product": launch, "start_week": 30, "stop_week": None, "copies": 3})
        if w > 0:
            for c in catalog:
                if c["pop"] <= 0.06 and c["title"].startswith(("Scalp", "Silicone")):
                    continue  # dead stock
                sold = int(max(0, random.gauss(c["pop"] * 9, 2.5)))
                stock[c["vid"]] = max(stock[c["vid"]] - sold, 0)
                if stock[c["vid"]] == 0 and random.random() < 0.25:
                    stock[c["vid"]] = random.randint(80, 200)
        price_bump = 1.1 if w >= 40 else 1.0
        products = []
        for c in catalog:
            p = c["price"] * (price_bump if c is catalog[0] else 1)
            products.append({"id": c["vid"], "title": c["title"], "handle": handle(c["title"]),
                             "product_type": "", "created_at": None, "image": None,
                             "variants": [{"id": c["vid"], "title": "Default", "price": p,
                                           "compare_at_price": round(p * 1.4), "available": stock[c["vid"]] > 0}]})
        ads = []
        for a in ads_state:
            if a["start_week"] > w:
                continue
            active = a["stop_week"] is None or w < a["stop_week"]
            sd = (start + dt.timedelta(days=a["start_week"])).isoformat()
            ed = None if active else (start + dt.timedelta(days=a["stop_week"] - 1)).isoformat()
            if a["id"].endswith("9001") and not active:
                ed = (start + dt.timedelta(days=a["start_week"] + 4)).isoformat()
            ads.append({"id": a["id"], "page_name": name, "active": active, "start": sd, "end": ed,
                        "copies": a["copies"], "group": a["id"], "title": a["product"]["title"],
                        "body": f"Order now with cash on delivery - {a['product']['title']}",
                        "links": [f"{url}/products/{handle(a['product']['title'])}"],
                        "format": "VIDEO", "platforms": ["facebook", "instagram"], "url": None})
        setup = {"theme": "Dawn" if si != 1 else "Impulse", "apps": APPS[: 4 + si % 3] + (["Kaching bundles"] if w >= 42 and si == 0 else []),
                 "free_shipping_threshold": 750 if si == 0 else (999 if w < 25 else 799) if si == 1 else None,
                 "offers": ["Cash on delivery", "Bundle / buy more save more"], "is_shopify": True}
        snaps.append({"name": name, "url": url, "date": date, "products": products,
                      "stock": {str(k): v for k, v in stock.items() if any(c["vid"] == k for c in catalog)},
                      "setup": setup, "ads": ads, "visits": visits if day.weekday() == 0 else None,
                      "followers": {"instagram": int(ig * (1 + 0.004 * w)), "tiktok": int(tt * (1 + 0.009 * w))} if day.weekday() == 0 else {}})
    history[name] = snaps

data = {"generated_at": dt.datetime(2026, 12, 14, 8, 0).isoformat() + "+00:00", "currency": "EGP",
        "conversion_rates": [0.01, 0.02, 0.03], "demo": True,
        "competitors": [analyze_competitor(h, [0.01, 0.02, 0.03]) for h in history.values()]}
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "demo-data.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False)
print("wrote", out, os.path.getsize(out), "bytes")
for c in data["competitors"]:
    s = c["summary"]
    print(c["name"], s["units_week"], s["revenue_week"], s["active_ads"], [r["tags"] for r in c["products"]][:4])
