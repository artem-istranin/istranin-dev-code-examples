# EDA report

Data: 3.6M browsing events in 493k sessions (15 Jan – 15 Apr 2019, shifted dates), 82k search queries, and a catalog of 66k SKUs. Code: `analysis.py` (prints all numbers to `results.txt`). A "session" is the 30-minute tracking session. There is no user ID, so journeys that span several sessions cannot be linked. Unless a bullet says otherwise, rates exclude 6–7 Feb because tracking dropped out on those days (see the second plot).

Data-quality issues that change conclusions:
- **Remove events cannot be linked to products.** Only 0.26% of remove SKUs match an add or detail SKU in the same session. The remove SKU IDs seem to use a different ID scheme, so cart removals are left out of the product analyses.
- **Two "products" are probably not products.** Two SKUs account for 764 of 7,487 purchase events (10%). They are never viewed or added, have no catalog data, and only appear alongside other purchases, so they look like fees or service line items. Left in, they would be the #1 and #2 "best sellers", so they are excluded from Aim 3.
- **Sessions look truncated at about 200 events.** 116 sessions have 199 or more events.

## Aim 1: Funnel
![Session funnel from all sessions to purchase](plots/1_funnel.png)
- Of 490,573 sessions, 66.2% view at least one product, 4.3% add to cart and 1.05% (5,166) buy. The **largest loss is view → cart: only 6.5% of sessions that view a product add anything to the cart.** Cart → purchase converts at 24.4%.
- 18.8% of sessions (92,138) have a single event, meaning they bounce right away. Another 33.8% never open a product page.
- 14% of buying sessions (705 of 5,166) have no add-to-cart event in the same session. The cart was probably filled in an earlier session, so the 76% "cart abandonment" measured within a session overstates true abandonment.

![Daily sessions and conversion rates](plots/1_daily.png)
- Traffic fell steadily, from about 8,300 sessions a day in January to about 4,000 in April (−52%). The purchase rate stayed flat at 0.98–1.15% per month. **The drop in orders comes from traffic, not conversion.**
- Tracking failed on 6–7 Feb: 0 add events and 91 detail views, against about 12,000 detail views on a normal day. Those two days are excluded from all rates.
- On 11–15 Apr the add-to-cart rate jumps to 7.1% (from 4.0% over the four weeks before), and the purchase rate rises to 1.6% (from 0.94%). The cause is unknown (a promotion or a tracking change), so these days should be checked before using them as a baseline.

![Add and purchase rate by number of products viewed](plots/1_depth.png)
- Conversion rises steadily with the number of distinct products viewed in a session: 0.8% purchase with 1 product, 2.4% with 4–6, and 7.3% with 21 or more. The add rate goes from 3.4% to 39.7%.
- The 40% of sessions that view exactly one product (194,824) convert at only 0.83%. **Sessions with 4 or more products viewed are 9.7% of sessions but 28% of purchasing sessions.** This is an association: shoppers who already intend to buy also browse more.

## Aim 2: Search
![Purchase rate by search usage, raw and within session-length bands](plots/2_search_purchase.png)
- Only 9.7% of browsing sessions use search. Those sessions account for 31.7% of purchasing sessions. Their purchase rate is 3.4%, against 0.80% for sessions without search. Sessions where a search result was clicked convert at 5.6%.
- Searching sessions are much longer (median 7–12 events against 2), and longer sessions buy more whatever happens in them. Within the same session-length band the gap shrinks to 1.3–2.0×: 0.89% vs 0.70% at 6–10 events, 4.3% vs 2.1% at 11–20, and 16.0% vs 10.3% at 41+. In short sessions (1–5 events) searchers actually buy less (0.02% vs 0.11%). **Search is associated with buying even after accounting for session length, but this does not show that search causes purchases.**
- Data quality: 7,527 of 55,221 search sessions (13.6%) have no browsing events and could not be included here.

![Search query outcomes and click positions](plots/2_search_quality.png)
- **78% of queries get no click.** 51.6% of queries return results that nobody clicks, and 26.4% have no result list logged. That second group could be zero-result searches or a logging gap; the data cannot tell them apart. Of the queries that do have results, 29.9% get a click.
- Clicks are concentrated at the top of the list: position 1 gets 19.1% of clicks, the top 3 get 39.3% and the top 10 get 68.8%. Ranking quality on the first few positions therefore matters most.
- Data quality: the logged result list is capped at 25 items (the median and the 90th percentile are both 25), and 8.6% of clicked SKUs are not in the logged list. Click positions are therefore approximate.

## Aim 3: Products and price
![Add and purchase rate per product view by price bucket](plots/3_price.png)
- **The add-to-cart rate per product view falls steadily with price:** 11.4% in price bucket 1 (cheapest decile) down to 1.8% in bucket 10, a 6.4× gap. The purchase rate per view falls from 1.8% to 0.26%.
- Views lean heavily toward expensive items. Bucket 10 gets 179k views (25% of priced views) and bucket 1 only 11k (1.6%). Purchase counts peak in bucket 8 (1,009 purchases), so mid-to-high priced items still produce most orders.
- The pattern also holds inside product categories, so it is not just a category mix effect. Cheaper items (buckets 1–5) have a higher add rate than expensive ones (6–10) in 6 of 8 top-level categories, including the three that hold 99% of product views (7.8% vs 2.9%, 7.5% vs 2.3% and 5.1% vs 3.5%).

![Demand concentration and add rate by product popularity](plots/3_popularity.png)
- Demand is concentrated. The top 1% of viewed SKUs get 19.7% of views and 29.5% of purchases, and the top 10% get 61.8% of views. Only 2,966 of 25,228 viewed SKUs (11.8%) were bought in the same session as a view.
- Overall, more popular products have a *lower* add rate per view (7.0% for SKUs with one view down to 2.9% for SKUs with 300+ views). **Within a price tier the effect disappears:** mid-price items stay at 4.4–4.9% and expensive items at 2.3–2.6% regardless of popularity. Popular products are simply more expensive (median price bucket 9 against 3 for single-view SKUs). Price, not popularity, is the variable associated with conversion.

## Summary
- **Orders fell because traffic fell, not because conversion fell.** Daily sessions dropped by about 52% from January to April while the purchase rate held at about 1%. Getting traffic back is the biggest lever for next quarter.
- **The main funnel leak is product page → cart.** Only 6.5% of sessions that view a product add to cart, compared with 24% for cart → purchase within the same session. Expensive items have the weakest add rate (1.8% per view in the top price decile against 11.4% in the cheapest), yet they get the most views. Product pages for high-price items are the clearest place to experiment.
- **Search is used in under 10% of sessions but is associated with 32% of purchasing sessions,** and searchers still convert 1.3–2× better at the same session length. However, 78% of queries get no click and 26% have no results logged, so search coverage and relevance look like a clear opportunity (association only, not proven causal).
- **Fix tracking before planning on these metrics.** The outage on 6–7 Feb, remove events whose SKU IDs don't match, non-product purchase SKUs (10% of purchase events), the unexplained jump in adds on 11–15 Apr and 14% of purchases with no add in the session all bias funnel and product metrics.
