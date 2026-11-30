# EDA report

Data: 3.6M browsing events (493k sessions), 82k search queries, and a catalog of 66k SKUs, covering 15 Jan to 15 Apr 2019 (timestamps shifted). Reproduce with `python prep.py && python analysis.py`; the key numbers are written to `work/stats.json`. Units: a "session" is the tracker's 30-minute session, and "conversion" means the share of sessions with at least one purchase event. I removed 138 exact duplicate event rows.

## Aim 1: Funnel
![Daily sessions and session conversion rate, with tracking outage marked](plots/1a_daily_sessions_conversion.png)
- **Data quality: product tracking failed on 6–7 Feb.** On 6 Feb, 1,523 sessions logged only 91 product-detail events and no add-to-cart events (about 0.06 detail views per session, against a median of 2.0 per session on a typical day). Conversion that day falls to 0.2%. These two days are excluded from every funnel and search figure below. Left in, they would look like a sudden drop in conversion.
- Traffic halved over the quarter, from about 8,570 sessions/day in the first two weeks to about 4,270/day in 1–14 Apr. Session conversion stayed flat at 1.05% then and 1.09% later. **The volume drop comes from traffic, not from the on-site funnel.**
- From 11 to 14 Apr, conversion rose to 1.57% and add-to-cart to 7.0% of sessions, against 0.95% and 4.0% over the previous four weeks. The data has no campaign information to explain this. It may be a promotion and should be checked with marketing. (15 Apr is a partial day.)

![Session funnel from all sessions to purchase](plots/1b_session_funnel.png)
- Of 490,573 sessions, 18.8% bounce (one event) and 66.2% view at least one product. Only 4.3% add to cart and 1.05% purchase.
- **The biggest loss is between viewing and adding to cart.** 93.5% of sessions that view a product never add one (6.5% go on). Of sessions that add to cart, 24.4% purchase in the same session.
- 705 of 5,166 purchasing sessions (13.6%) have no add-to-cart event in that session, so carts carry over between sessions. Session-level add-to-purchase rates therefore understate how many carts are eventually bought.
- **Data quality: cart removals cannot be analysed by product.** Only 25 of the 4,703 SKU hashes in `remove` events ever appear in detail or add events, and 99.9% of them have no catalog price. Removal SKUs seem to be hashed differently, so "which products get removed" is not answerable from this data.

![Add-to-cart and purchase rate by number of products viewed](plots/1c_conversion_by_products_viewed.png)
- Engagement and conversion rise together. Sessions viewing 1 product add to cart 3.4% of the time and buy 0.8% of the time. At 5 products this is 12.1% and 2.4%; at 10 or more it is 27.4% and 5.1%.
- This is an association: shoppers who already intend to buy browse more. It does not show that pushing more product views would raise sales.
- 77% of sessions that view a product view only 1–2 products (250k of 325k). This shallow-browsing majority converts at 0.8–1.4%.

## Aim 2: Search
![Purchase rate for sessions with and without search, overall and within equal browsing depth](plots/2a_search_vs_conversion.png)
- Search is used in 10.0% of sessions, but those sessions account for **32.5% of all buying sessions**. Sessions with search convert at 3.44%, against 0.80% for sessions without (4.3×).
- The gap is not just because searchers browse more. At equal browsing depth, sessions with search still convert 2–6× as often: 4.4% vs 0.7% at 1–2 products viewed, and 6.5% vs 2.7% at 6–10. Search is strongly associated with buying. It most likely signals purchase intent, so this does not prove that search causes the purchases.
- **Data quality:** search logging is missing or partial from 3 to 7 Feb (no queries on 4 and 6 Feb). Sessions from those days are excluded so that searchers are not labelled as non-searchers. Also, 7,527 search sessions (13.6%) have no matching browsing session and are left out of this comparison.

![Purchase rate by search outcome, and weekly zero-result and click rates](plots/2b_search_outcomes.png)
- **26.4% of queries return no results** (the result list is empty). The weekly rate rose from about 23% in January–February to 29–34% from March on. 9,162 search sessions (19% of search sessions) saw only zero-result searches and converted at 3.0%.
- Search sessions with a clicked result convert at 5.6%. Sessions that saw results but had no recorded click convert at 2.1%.
- **Data quality: click tracking changed in the week of 28 Jan.** The share of queries with a recorded click jumped from 11.0% to 23.0% in one week while the zero-result rate stayed flat, which points to a logging change rather than shopper behaviour. Clicks before that week are under-counted, so some "no click" sessions actually clicked. Separately, 33% of click lists contain SKUs not in the logged result list, which is capped at 25 items. Click-through rates should not be compared across that boundary.

## Aim 3: Products and price
![Detail views, add-to-cart rate and purchases per add by price bucket](plots/3a_price_buckets.png)
- Each price bucket holds about 3,100–3,400 catalog SKUs, but attention goes to expensive items. Bucket 10 gets 239k detail views against 15k for bucket 1 (16×), and buckets 8–10 take 63% of all priced detail views.
- **Add-to-cart per view falls steadily with price**, from 10.9 per 100 views in bucket 1 to 1.7 in bucket 10. In practice, shoppers look at expensive products far more than they add them.
- Purchases per add show no clear price trend: 15–24 per 100 adds in every bucket. Bucket 8 has the most purchase events overall (1,416). Once a product is in the cart, price is not strongly associated with whether it gets bought. Note that this compares SKU-level totals; it does not follow individual add-to-purchase pairs.
- **Data quality:** 773 purchase events (10.4%) have no price or category. 764 of them come from just 2 SKUs that are never viewed or added and are always bought alongside other items. They are probably non-product line items such as shipping or a service, so they are excluded from price figures and should not count as products sold.

![Concentration of views and purchases across SKUs, and add-to-cart rate by popularity decile within price groups](plots/3b_popularity.png)
- Demand is concentrated. Of 66,386 catalog SKUs, only 25,236 were viewed. Among viewed SKUs, the top 1% take 21.6% of views and 16.8% of purchases, and the top 10% take 64% of views and 57% of purchases. 62% of viewed SKUs were never added to a cart.
- Across all SKUs, the most-viewed decile seems to convert worst: 2.9 adds per 100 views, against 6.3 for the least-viewed. **That pattern is caused by price mix** (Simpson's paradox). Popular SKUs are pricier, with an average price bucket of 8.1 in the top decile against 4.2 in the bottom. Within each price group the add rate barely changes with popularity: about 8–10 for cheap items, 4–5 for mid-priced and 2–3 for expensive.
- Popularity (views) is therefore not associated with a lower add-to-cart rate once price is held constant. Price is the stronger correlate.

## Summary
- **Most shoppers are lost between viewing a product and adding it to cart.** 66% of sessions view a product but only 4.3% add one (6.5% of viewers), against 24% of carts bought in-session. This step is where next quarter's work has the most room. Expensive items, which get most of the views, are the weakest at this step (1.7 adds per 100 views in the top price bucket against 10.9 in the cheapest).
- **Search sessions are 10% of traffic but 32.5% of buyers**, and convert 2–6× as often even at equal browsing depth. Meanwhile, 26% of queries return nothing, rising to about 30–34% since March. Fixing zero-result searches is a concrete opportunity. The link between search and buying is an association (intent), not a proven effect.
- **Traffic halved over the quarter (about 8.6k to about 4.3k sessions/day) while conversion held at about 1.0–1.1%.** The revenue risk comes from acquisition, not from the on-site funnel. The jump in conversion and add-to-cart on 11–14 Apr (1.6% and 7.0%) is worth checking with marketing.
- **Price, not popularity, is the main correlate of add-to-cart.** The apparent "popular items convert worse" pattern disappears within price groups. Demand is concentrated: the top 10% of SKUs take 57% of purchases and 62% of viewed SKUs are never added to a cart.
- **Fix tracking before relying on these metrics:** product and search events were lost on 3–7 Feb, search click logging changed in late January, cart-removal SKUs cannot be linked to products, and 10% of purchase events are non-product items without catalog data.
