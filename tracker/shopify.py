"""Read a Shopify store's public catalog, stock levels and setup."""
import json
import re
import time

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; CompetitorTracker/1.0)"}

# Script/host fingerprints of common Shopify apps (extend as you find more)
APP_SIGNATURES = {
    "Klaviyo": "klaviyo.com",
    "Judge.me reviews": "judge.me",
    "Loox reviews": "loox.io",
    "Yotpo": "yotpo.com",
    "Stamped reviews": "stamped.io",
    "ReConvert upsell": "reconvert",
    "Zipify OneClickUpsell": "zipify",
    "Frequently Bought Together": "frequently-bought",
    "Bold apps": "boldapps.net",
    "Vitals": "vitals.co",
    "PageFly": "pagefly",
    "GemPages": "gempages",
    "Shogun": "getshogun",
    "Smile rewards": "smile.io",
    "Privy": "privy.com",
    "Omnisend": "omnisend",
    "Hotjar": "hotjar.com",
    "Meta Pixel": "connect.facebook.net",
    "TikTok Pixel": "analytics.tiktok.com",
    "Snap Pixel": "sc-static.net",
    "Google Analytics": "googletagmanager.com",
    "Tidio chat": "tidio",
    "WhatsApp button": "wa.me",
    "EasySell COD form": "easysell",
    "Releasit COD form": "releasit",
    "Kaching bundles": "kaching",
    "Fast Bundle": "fastbundle",
}


def _base(url):
    return url.rstrip("/")


def fetch_products(url, session=None, max_pages=40):
    """All products from /products.json (public on most Shopify stores)."""
    s = session or requests.Session()
    products = []
    for page in range(1, max_pages + 1):
        r = s.get(f"{_base(url)}/products.json", params={"limit": 250, "page": page},
                  headers=UA, timeout=30)
        if r.status_code != 200:
            if page == 1:
                raise RuntimeError(f"products.json not available ({r.status_code}) - probably not a Shopify store")
            break
        batch = r.json().get("products", [])
        if not batch:
            break
        products.extend(batch)
        if len(batch) < 250:
            break
        time.sleep(0.5)
    out = []
    for p in products:
        variants = []
        for v in p.get("variants", []):
            variants.append({
                "id": v.get("id"),
                "title": v.get("title"),
                "price": _num(v.get("price")),
                "compare_at_price": _num(v.get("compare_at_price")),
                "available": bool(v.get("available")),
            })
        out.append({
            "id": p.get("id"),
            "title": p.get("title"),
            "handle": p.get("handle"),
            "product_type": p.get("product_type"),
            "created_at": p.get("created_at"),
            "published_at": p.get("published_at"),
            "image": (p.get("images") or [{}])[0].get("src") if p.get("images") else None,
            "variants": variants,
        })
    return out


def _num(x):
    try:
        return float(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


ONLY_RE = re.compile(r"only\s+(?:add\s+)?(\d+)", re.I)


def probe_stock(url, variant_id, session_factory=requests.Session, ask=9999):
    """Estimate a variant's stock by asking the cart for more than it holds.

    Returns an int (units in stock), 0 when sold out, or None when the store
    doesn't track stock / allows overselling / hides it.
    Uses a fresh cart each time and clears it afterwards.
    """
    s = session_factory()
    base = _base(url)
    try:
        r = s.post(f"{base}/cart/add.js", json={"items": [{"id": variant_id, "quantity": ask}]},
                   headers=UA, timeout=20)
        if r.status_code == 200:
            # Store accepted the whole amount -> not tracked / overselling allowed
            qty = _cart_qty(s, base, variant_id)
            return None if qty is None or qty >= ask else qty
        if r.status_code == 422:
            desc = ""
            try:
                desc = (r.json().get("description") or "")
            except ValueError:
                pass
            if "sold out" in desc.lower():
                return 0
            # Current Shopify behaviour: the max available was added to the cart
            qty = _cart_qty(s, base, variant_id)
            if qty:
                return qty
            m = ONLY_RE.search(desc)  # older behaviour: number is in the message
            if m:
                return int(m.group(1))
            if "maximum quantity" in desc.lower() or "can't add more" in desc.lower():
                return None
        return None
    except requests.RequestException:
        return None
    finally:
        try:
            s.post(f"{base}/cart/clear.js", headers=UA, timeout=20)
        except requests.RequestException:
            pass


def _cart_qty(s, base, variant_id):
    r = s.get(f"{base}/cart.js", headers=UA, timeout=20)
    if r.status_code != 200:
        return None
    for item in r.json().get("items", []):
        if item.get("variant_id") == variant_id or item.get("id") == variant_id:
            return int(item.get("quantity", 0))
    return 0


def fetch_stock(url, products, max_variants=300, delay=1.0, prober=probe_stock):
    """Stock for every variant (up to max_variants). {variant_id: int|None}"""
    stock = {}
    count = 0
    for p in products:
        for v in p["variants"]:
            if count >= max_variants:
                return stock
            if not v["available"]:
                stock[str(v["id"])] = 0
                continue
            stock[str(v["id"])] = prober(url, v["id"])
            count += 1
            time.sleep(delay)
    return stock


def fetch_setup(url, session=None):
    """Theme, apps, free-shipping message and checkout offers seen on the homepage."""
    s = session or requests.Session()
    r = s.get(_base(url), headers=UA, timeout=30)
    html = r.text if r.status_code == 200 else ""
    theme = None
    m = re.search(r"Shopify\.theme\s*=\s*(\{.*?\});", html)
    if m:
        try:
            t = json.loads(m.group(1))
            theme = t.get("schema_name") or t.get("name")
        except ValueError:
            pass
    if not theme:
        m = re.search(r'"schema_name"\s*:\s*"([^"]+)"', html)
        theme = m.group(1) if m else None
    low = html.lower()
    apps = sorted(name for name, sig in APP_SIGNATURES.items() if sig in low)
    free_ship = None
    m = re.search(r"free\s+shipping[^<]{0,60}?(\d[\d,\.]*)", html, re.I) or \
        re.search(r"شحن\s+مجاني[^<]{0,60}?(\d[\d,\.]*)", html)
    if m:
        free_ship = _num(m.group(1).replace(",", ""))
    offers = []
    for label, pat in [("Bundle / buy more save more", r"bundle|buy\s*\d|اشتري\s*\d|عرض"),
                       ("Cash on delivery", r"cash on delivery|الدفع عند الاستلام|\bcod\b"),
                       ("Discount code popup", r"discount code|كود خصم|coupon")]:
        if re.search(pat, html, re.I):
            offers.append(label)
    return {"theme": theme, "apps": apps, "free_shipping_threshold": free_ship, "offers": offers,
            "is_shopify": "cdn.shopify.com" in low or "shopify" in low}
