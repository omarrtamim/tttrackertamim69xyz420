# Competitor Tracker — by Tamim

A daily check of competitor stores, with a dashboard. Every day at 06:00 Cairo time GitHub runs the tracker for free, saves a snapshot, and updates the dashboard page.

- **Every day:** catalog, stock, prices, ads, store setup
- **Once a week (Mondays):** traffic and followers (they change slowly, and these services charge per check). Change the day with `weekly_day` in `config.yaml`.

What it tracks per competitor:
- Stock per product → estimated units and revenue sold per day and per 7 days (Shopify stores)
- Best sellers, products that sell out often, dead stock, new launches, price changes, discounts
- Meta ads: which product each ad sells, days running, copies (scaling), ads stopped early, estimated sales from each ad
- Traffic → sales at 1%, 2% and 3% conversion
- Theme, apps, pixels, free-shipping threshold, offers (COD, bundles)
- Instagram and TikTok follower growth

All numbers are estimates from public signals, not the stores' real sales.

## Setup (about 15 minutes)

1. **Make a GitHub repository.** Create a new repo on github.com and upload everything in this folder (keep the `.github` folder; it may be hidden on your computer).
2. **Add your competitors.** Easiest: after step 4, open the dashboard → **Manage competitors** → connect to GitHub (the page shows how to make the token) → **Add a competitor**. Or edit `competitors.json` directly. Per store, only `name` and `url` are required. Optional:
   - `facebook_page_id`: open the store's page in the Meta Ad Library; the number after `view_all_page_id=` in the address.
   - `instagram`, `tiktok`: usernames without @.
   - `monthly_visits`: type a number if you don't use Similarweb.
3. **Add keys (optional, each turns on one part).** Repo → Settings → Secrets and variables → Actions → New repository secret:
   - `SERPAPI_KEY`: Meta ads, from serpapi.com (paid service that reads the Ad Library).
   - `SIMILARWEB_KEY`: traffic, from Similarweb's API (paid; small stores often have no data).
   - `APIFY_TOKEN`: Instagram/TikTok followers, from apify.com.
   Without a key, that part of the dashboard says so and everything else still works.
4. **Turn on the dashboard.** Settings → Pages → Source: "Deploy from a branch", branch `main`, folder `/docs`. Your dashboard link appears there.
   Note: on a free account, a GitHub Pages site is public even if the repo is private. Use a hard-to-guess repo name, or a paid plan for private Pages.
5. **Run it once now.** Actions tab → "Daily competitor check" → Run workflow. The first run also checks traffic and followers. After that it runs every day at 06:00 Cairo time.

Sales numbers appear after the **second** daily run (the next day), because they come from the change in stock between two days. The "vs 7 days before" comparison needs two weeks of history.
Until your first run, the dashboard shows demo data for fictional stores.

## Good to know

- **Stock check:** it adds a large quantity to a fresh cart, reads how many Shopify put in, then empties the cart. It only works on stores that track stock and don't allow overselling. It goes against most stores' terms of use; it runs once a day with a pause between requests. Turn it off with `stock_check: enabled: false`.
- **Meta ads:** Meta's official API doesn't include normal product ads shown in Egypt, so the tracker uses SerpApi, which reads the public Ad Library. Meta shows no spend or results for these ads; "which ad sells" is matched by the product page the ad links to.
- **Non-Shopify stores** (WooCommerce, EasyOrders, YouCan…): the catalog and stock parts are skipped; ads, traffic and followers still work.

## Files

- `competitors.json`: the stores you track (edited from the dashboard)
- `config.yaml`: settings
- `tracker/`: the tracker code (`run.py` is the daily job)
- `docs/index.html`: the dashboard; reads `docs/data.json`
- `data/snapshots/`: one file per day (the history)

**GitHub free minutes:** public repos have no limit. Private repos get 2,000 free minutes a month; each run takes about 1 minute plus ~1 second per product variant checked, so 5 stores with ~100 variants each is roughly 10 minutes a day (~300 a month). Lower `max_variants_per_store` if you get close.
- `tests/`: offline tests and the demo data generator

Run locally: `pip install -r requirements.txt` then `python -m tracker.run`.
