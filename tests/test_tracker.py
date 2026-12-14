"""Offline tests with fake store responses: python -m pytest tests  (or python tests/test_tracker.py)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tracker import shopify  # noqa: E402
from tracker.analyze import match_ad  # noqa: E402


class Resp:
    def __init__(self, code, data=None, text=""):
        self.status_code, self._d, self.text = code, data, text

    def json(self):
        return self._d


def fake_session(stock, tracked=True):
    class S:
        def __init__(self):
            self.cart = {}

        def post(self, url, json=None, headers=None, timeout=None):
            if url.endswith("/cart/clear.js"):
                self.cart = {}
                return Resp(200, {})
            item = json["items"][0]
            vid, q = item["id"], item["quantity"]
            if not tracked:
                self.cart[vid] = q
                return Resp(200, {})
            if stock == 0:
                return Resp(422, {"description": "The product 'X' is already sold out."})
            if q > stock:
                self.cart[vid] = stock  # current Shopify: adds what's available
                return Resp(422, {"description": "You can't add more X to the cart."})
            self.cart[vid] = q
            return Resp(200, {})

        def get(self, url, headers=None, timeout=None):
            return Resp(200, {"items": [{"variant_id": k, "quantity": v} for k, v in self.cart.items()]})
    return S


def test_probe():
    assert shopify.probe_stock("https://x", 1, session_factory=fake_session(37)) == 37
    assert shopify.probe_stock("https://x", 1, session_factory=fake_session(0)) == 0
    assert shopify.probe_stock("https://x", 1, session_factory=fake_session(5, tracked=False)) is None


def test_match():
    products = [{"handle": "rose-oil", "title": "Rose Lip Oil"}, {"handle": "mask", "title": "Clay Mask"}]
    by = {p["handle"]: p for p in products}
    assert match_ad({"links": ["https://s.com/collections/all/products/rose-oil?v=1"]}, by, products) == "rose-oil"
    assert match_ad({"links": ["https://s.com/"], "body": "Our new clay mask is here"}, by, products) == "mask"
    assert match_ad({"links": [], "body": "Sale today"}, by, products) is None


def test_setup():
    html = ('<script>Shopify.theme = {"name":"Dawn copy","schema_name":"Dawn"};</script>'
            '<script src="https://static.klaviyo.com/x.js"></script><div>Free shipping over 750 EGP</div>'
            '<div>الدفع عند الاستلام</div>')

    class S:
        def get(self, *a, **k):
            return Resp(200, text=html)
    s = shopify.fetch_setup("https://x", session=S())
    assert s["theme"] == "Dawn" and "Klaviyo" in s["apps"] and s["free_shipping_threshold"] == 750
    assert "Cash on delivery" in s["offers"]


if __name__ == "__main__":
    test_probe(); test_match(); test_setup()
    print("all tests passed")
