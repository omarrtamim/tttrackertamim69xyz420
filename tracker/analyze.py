"""Turn weekly snapshots into the numbers the dashboard shows."""
import datetime as dt
import re
import statistics
from urllib.parse import urlparse

HANDLE_RE = re.compile(r"/products/([^/?#]+)")


def _min_price(p):
    prices = [v["price"] for v in p["variants"] if v.get("price") is not None]
    return min(prices) if prices else None


def _compare_price(p):
    c = [v["compare_at_price"] for v in p["variants"] if v.get("compare_at_price")]
    return max(c) if c else None


def _sold_out(p):
    return all(not v["available"] for v in p["variants"]) if p["variants"] else False


def _days(start, end_or_today):
    try:
        a = dt.date.fromisoformat(start)
        b = dt.date.fromisoformat(end_or_today)
        return max((b - a).days, 0) + 1
    except (TypeError, ValueError):
        return None


def match_ad(ad, products_by_handle, products):
    """Which product an ad sells: by its link, then by product title in its text."""
    for link in ad.get("links") or []:
        m = HANDLE_RE.search(urlparse(link).path)
        if m and m.group(1) in products_by_handle:
            return m.group(1)
    text = f"{ad.get('title') or ''} {ad.get('body') or ''}".lower()
    best = None
    for p in products:
        t = (p["title"] or "").lower().strip()
        if len(t) >= 4 and t in text and (best is None or len(t) > len(best[1])):
            best = (p["handle"], t)
    return best[0] if best else None


def ad_status(ad, days):
    if ad["active"]:
        if ad["copies"] >= 3:
            return "Scaling"
        if days is not None and days >= 30:
            return "Likely winner"
        if days is not None and days <= 7:
            return "Testing"
        return "Running"
    if days is not None and days <= 7:
        return "Stopped early (likely failed)"
    return "Stopped"


def _drops(a, b, price_of):
    """{variant_id: (units, revenue)} sold between two snapshots, plus restocked ids."""
    sa, sb = a.get("stock") or {}, b.get("stock") or {}
    out, restocked = {}, set()
    for vid, now in sb.items():
        before = sa.get(vid)
        if now is None or before is None:
            continue
        if now < before:
            out[vid] = (before - now, (before - now) * price_of.get(vid, 0))
        elif now > before:
            restocked.add(vid)
    return out, restocked


def _price_map(snap):
    return {str(v["id"]): v.get("price") or 0 for q in snap.get("products") or [] for v in q["variants"]}


def _index_days_ago(history, days):
    """Index of the latest snapshot at least `days` days older than the newest one."""
    end = dt.date.fromisoformat(history[-1]["date"])
    best = 0
    for i, s in enumerate(history):
        if (end - dt.date.fromisoformat(s["date"])).days >= days:
            best = i
    return best


def _last(history, key, sub=None):
    for s in reversed(history):
        v = s.get(key)
        if sub and isinstance(v, dict):
            v = v.get(sub)
        if v is not None:
            return v, s["date"]
    return None, None


def analyze_competitor(history, rates, today=None):
    """history: this competitor's snapshots (daily), oldest first."""
    cur = history[-1]
    today = today or cur["date"]
    n = len(history)
    b7 = _index_days_ago(history, 7)
    base = history[b7] if n > 1 else None          # snapshot ~7 days ago
    window = history[b7:]                           # snapshots in the last 7 days
    products = cur.get("products") or []
    by_handle = {p["handle"]: p for p in products}
    base_products = {p["handle"]: p for p in (base or {}).get("products") or []} if base is not cur else {}
    stock = cur.get("stock") or {}

    # per-variant sales: last day and last 7 days
    day_drop, _ = _drops(history[-2], cur, _price_map(cur)) if n > 1 else ({}, set())
    week_drop, restocked = {}, set()
    for a, b in zip(window, window[1:]):
        d, r = _drops(a, b, _price_map(b))
        restocked |= r
        for vid, (u, rv) in d.items():
            pu, pr = week_drop.get(vid, (0, 0.0))
            week_drop[vid] = (pu + u, pr + rv)

    # --- ads ---
    ads_out, ads_by_product = [], {}
    base_ads = {a["id"]: a for a in (base or {}).get("ads") or []} if base is not cur else {}
    for ad in cur.get("ads") or []:
        days = _days(ad.get("start"), ad.get("end") or today)
        handle = match_ad(ad, by_handle, products)
        row = {**ad, "days": days, "product": handle,
               "product_title": by_handle[handle]["title"] if handle else None,
               "status": ad_status(ad, days),
               "new_this_week": base is not None and ad["id"] not in base_ads,
               "stopped_this_week": bool(base_ads.get(ad["id"], {}).get("active")) and not ad["active"]}
        ads_out.append(row)
        if handle and ad["active"]:
            ads_by_product.setdefault(handle, []).append(row)

    # sell-out events per product (became sold out) over the last 30 days
    b30 = _index_days_ago(history, 30)
    sellouts = {}
    for a, b in zip(history[b30:], history[b30 + 1:]):
        pa = {p["handle"]: p for p in a.get("products") or []}
        for p in b.get("products") or []:
            if p["handle"] in pa and not _sold_out(pa[p["handle"]]) and _sold_out(p):
                sellouts[p["handle"]] = sellouts.get(p["handle"], 0) + 1

    # dead stock: tracked stock unchanged over the last 14+ days
    b14 = _index_days_ago(history, 14)
    span14 = (dt.date.fromisoformat(cur["date"]) - dt.date.fromisoformat(history[b14]["date"])).days >= 14

    rows, tracked_any = [], False
    for p in products:
        vids = [str(v["id"]) for v in p["variants"]]
        known = [stock.get(v) for v in vids if stock.get(v) is not None]
        tracked = bool(known)
        tracked_any = tracked_any or tracked
        stock_now = sum(known) if tracked else None
        u7 = sum(week_drop.get(v, (0, 0))[0] for v in vids)
        r7 = sum(week_drop.get(v, (0, 0))[1] for v in vids)
        u1 = sum(day_drop.get(v, (0, 0))[0] for v in vids)
        dead = False
        if tracked and span14 and stock_now:
            totals = set()
            for s in history[b14:]:
                st = s.get("stock") or {}
                vals = [st.get(v) for v in vids if st.get(v) is not None]
                totals.add(sum(vals) if vals else None)
            dead = None not in totals and len(totals) == 1
        price = _min_price(p)
        old = base_products.get(p["handle"])
        old_price = _min_price(old) if old else None
        prod_ads = ads_by_product.get(p["handle"], [])
        is_new = base is not None and base is not cur and p["handle"] not in base_products
        rows.append({
            "handle": p["handle"], "title": p["title"], "image": p.get("image"),
            "type": p.get("product_type"), "price": price, "compare_at": _compare_price(p),
            "old_price": old_price if old_price not in (None, price) else None,
            "stock": stock_now, "tracked": tracked,
            "units_day": u1 if tracked and n > 1 else None,
            "units_week": u7 if tracked and n > 1 else None,
            "revenue_week": round(r7, 2) if tracked and n > 1 else None,
            "restocked": any(v in restocked for v in vids), "sold_out_now": _sold_out(p),
            "sellouts_30d": sellouts.get(p["handle"], 0), "dead_stock": dead,
            "active_ads": len(prod_ads), "ad_copies": sum(a["copies"] for a in prod_ads),
            "is_new": is_new, "created_at": p.get("created_at"),
        })

    # split each product's 7-day units over its active ads (by copies)
    units_by_handle = {r["handle"]: r["units_week"] for r in rows}
    for handle, ads in ads_by_product.items():
        u = units_by_handle.get(handle)
        w = sum(a["copies"] for a in ads) or 1
        for a in ads:
            a["est_units_week"] = round(u * a["copies"] / w, 1) if u is not None else None

    sold_vals = sorted((r["units_week"] for r in rows if r["units_week"]), reverse=True)
    top_cut = sold_vals[:3][-1] if sold_vals else None
    for r in rows:
        tags = []
        if top_cut and r["units_week"] and r["units_week"] >= top_cut:
            tags.append("Best seller")
        if r["sellouts_30d"] >= 2:
            tags.append("Sells out often")
        if r["dead_stock"]:
            tags.append("Dead stock")
        if r["is_new"] and r["active_ads"]:
            tags.append("Testing (new + ads)")
        elif r["is_new"]:
            tags.append("New")
        if r["restocked"]:
            tags.append("Restocked")
        r["tags"] = tags
    rows.sort(key=lambda r: (-(r["units_week"] or 0), -r["active_ads"], r["title"] or ""))

    # --- traffic (weekly value, latest known) ---
    prices = [r["price"] for r in rows if r["price"]]
    aov = round(statistics.median(prices), 2) if prices else None
    visits, visits_date = _last(history, "visits")
    traffic = [{"rate": rt, "orders_month": round(visits * rt), "revenue_month": round(visits * rt * aov)}
               for rt in rates] if visits and aov else None

    # --- daily series ---
    series = []
    for i, s in enumerate(history):
        u = rv = None
        if i > 0:
            d, _ = _drops(history[i - 1], s, _price_map(s))
            u = sum(x[0] for x in d.values())
            rv = round(sum(x[1] for x in d.values()), 2)
        f = s.get("followers") or {}
        series.append({"date": s["date"], "units": u, "revenue": rv,
                       "instagram": f.get("instagram"), "tiktok": f.get("tiktok"),
                       "active_ads": sum(1 for a in s.get("ads") or [] if a.get("active")) if s.get("ads") is not None else None,
                       "products": len(s.get("products") or [])})

    def growth(key):
        vals = [x[key] for x in series if x[key] is not None]
        return vals[-1] - vals[-2] if len(vals) >= 2 else None   # followers are checked weekly

    # previous 7 days, for the change figure
    b14b = _index_days_ago(history, 14)
    prev_units = prev_rev = None
    if (dt.date.fromisoformat(history[b7]["date"]) - dt.date.fromisoformat(history[b14b]["date"])).days >= 7:
        pw = series[b14b + 1:b7 + 1]
        prev_units = sum(x["units"] or 0 for x in pw)
        prev_rev = round(sum(x["revenue"] or 0 for x in pw), 2)

    has = n > 1 and tracked_any
    ig, _ = _last(history, "followers", "instagram")
    tt, _ = _last(history, "followers", "tiktok")
    return {
        "events": build_events(history),
        "name": cur["name"], "url": cur["url"], "date": cur["date"], "error": cur.get("error"),
        "summary": {
            "products": len(rows), "new_products": sum(1 for r in rows if r["is_new"]),
            "units_day": sum(r["units_day"] or 0 for r in rows) if has else None,
            "units_week": sum(r["units_week"] or 0 for r in rows) if has else None,
            "revenue_week": round(sum(r["revenue_week"] or 0 for r in rows), 2) if has else None,
            "prev_units_week": prev_units if has else None, "prev_revenue_week": prev_rev if has else None,
            "stock_tracked_share": round(sum(1 for r in rows if r["tracked"]) / len(rows), 2) if rows else 0,
            "active_ads": sum(1 for a in ads_out if a["active"]) if cur.get("ads") is not None else None,
            "visits_month": visits, "visits_date": visits_date, "aov": aov, "traffic": traffic,
            "instagram": ig, "tiktok": tt,
            "instagram_growth": growth("instagram"), "tiktok_growth": growth("tiktok"),
            "days_tracked": n, "first_date": history[0]["date"],
        },
        "products": rows,
        "ads": sorted(ads_out, key=lambda a: (not a["active"], -(a.get("est_units_week") or 0), -(a["days"] or 0))),
        "setup": cur.get("setup") or {}, "series": series,
    }


def build_events(history):
    """Everything that changed week to week, newest first."""
    events = []
    for i in range(1, len(history)):
        a, b = history[i - 1], history[i]
        date = b["date"]
        pa = {p["handle"]: p for p in a.get("products") or []}
        pb = {p["handle"]: p for p in b.get("products") or []}
        ads_b = b.get("ads") or []
        ad_handles = set()
        for ad in ads_b:
            h = match_ad(ad, pb, b.get("products") or [])
            if h and ad.get("active"):
                ad_handles.add(h)
        for h in pb.keys() - pa.keys():
            testing = h in ad_handles
            events.append({"date": date, "kind": "launch",
                           "text": f"New product: {pb[h]['title']}" + (" — already running ads (testing)" if testing else "")})
        for h in pa.keys() - pb.keys():
            events.append({"date": date, "kind": "removed", "text": f"Removed product: {pa[h]['title']}"})
        for h in pa.keys() & pb.keys():
            x, y = _min_price(pa[h]), _min_price(pb[h])
            if x is not None and y is not None and x != y:
                events.append({"date": date, "kind": "price",
                               "text": f"Price {'up' if y > x else 'down'}: {pb[h]['title']} {x:g} → {y:g}"})
            ca, cb = _compare_price(pa[h]), _compare_price(pb[h])
            if cb and y and cb > y and not (ca and x and ca > x):
                events.append({"date": date, "kind": "discount",
                               "text": f"Discount shown: {pb[h]['title']} {round(100 * (1 - y / cb))}% off"})
            if not _sold_out(pa[h]) and _sold_out(pb[h]):
                events.append({"date": date, "kind": "soldout", "text": f"Sold out: {pb[h]['title']}"})
        if a.get("ads") is not None and b.get("ads") is not None:
            prev = {ad["id"]: ad for ad in a["ads"]}
            for ad in ads_b:
                old = prev.get(ad["id"])
                label = ad.get("title") or (ad.get("body") or "")[:50] or ad["id"]
                if old is None and ad["active"]:
                    events.append({"date": date, "kind": "ad_new", "text": f"New ad: {label}"})
                elif old and old.get("active") and not ad["active"]:
                    d = _days(ad.get("start"), ad.get("end") or date)
                    events.append({"date": date, "kind": "ad_stop",
                                   "text": f"Ad stopped after {d} days: {label}" + (" (likely failed)" if d and d <= 7 else "")})
                elif old and ad["copies"] > old.get("copies", 1):
                    events.append({"date": date, "kind": "ad_scale",
                                   "text": f"Ad scaling: {label} now {ad['copies']} copies (was {old.get('copies', 1)})"})
        sa, sb = a.get("setup") or {}, b.get("setup") or {}
        for app in sorted(set(sb.get("apps", [])) - set(sa.get("apps", []))):
            events.append({"date": date, "kind": "setup", "text": f"Added app: {app}"})
        for app in sorted(set(sa.get("apps", [])) - set(sb.get("apps", []))):
            events.append({"date": date, "kind": "setup", "text": f"Removed app: {app}"})
        if sa.get("theme") and sb.get("theme") and sa["theme"] != sb["theme"]:
            events.append({"date": date, "kind": "setup", "text": f"Theme changed: {sa['theme']} → {sb['theme']}"})
        if sa.get("free_shipping_threshold") != sb.get("free_shipping_threshold"):
            if sa.get("free_shipping_threshold") is not None or sb.get("free_shipping_threshold") is not None:
                events.append({"date": date, "kind": "offer",
                               "text": f"Free shipping threshold: {sa.get('free_shipping_threshold')} → {sb.get('free_shipping_threshold')}"})
        for o in sorted(set(sb.get("offers", [])) - set(sa.get("offers", []))):
            events.append({"date": date, "kind": "offer", "text": f"New offer on site: {o}"})
    events.sort(key=lambda e: e["date"], reverse=True)
    return events
