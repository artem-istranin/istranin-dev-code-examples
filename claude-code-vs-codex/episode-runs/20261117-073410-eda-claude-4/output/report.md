# EDA report

Data: 3.6 M browsing events (493,356 sessions), 81,984 search queries and a 66,386-SKU catalog, covering roughly 13 weeks. The vendor shifted timestamps by an unknown number of weeks, so calendar dates are approximate. Weekday patterns are intact. All numbers come from `analysis.py`; the full outputs are in `work/stats.json`. I removed 138 exact duplicate event rows. The README lists `event_type` values `{pageview, event}`, but the data actually uses `event_product`. Conversion is measured within a session because there is no user ID, so a cart that is completed in a later session counts as lost.

## Aim 1: Funnel
![Session funnel from visit to purchase](plots/01_funnel.png)
- 493,356 sessions → 325,537 (66.0%) viewed at least one product → 21,252 (4.3%) added to cart → 5,185 (1.05%) purchased.
- **The biggest loss is between viewing a product and adding it to the cart.** Only 6.5% of product-viewing sessions add anything, so 93.5% leave without adding. From add to purchase the rate is 24.4%. Counting only sessions that both added and bought, it is 4,472 / 21,252 = 21.0%, which means **79% of carts are abandoned within the session**.
- 34% of sessions never open a product page, and 18.9% (93,041) are single-event bounces.
- Data quality: 713 purchasing sessions (13.8%) have no add-to-cart and 887 have no product view. At product level, 25% of purchased SKUs were never added in the same session. Checkout probably often happens in a new session, so the add→purchase rate is a lower bound. I could not use the 30,808 `remove` events for cart analysis: only 25 of the 4,703 removed SKU hashes match any viewed or added SKU, and 99.9% of them are missing from the priced catalog.

![Add-to-cart and purchase rate by number of products viewed in the session](plots/02_conversion_by_depth.png)
- Conversion rises steeply with how many products a session views. Sessions that view 1 product add to cart 3.4% of the time and buy 0.8% of the time. At 5–9 products the rates are 14.6% and 2.9%; at 20+ products they are 39.2% and 7.1%.
- 39.6% of sessions (195,392) view **exactly one product**, and they convert worst of all sessions that view products. These are probably landing-page visits that leave after one product. Recommendations or related products could get them to a second page. This is an association: shoppers who already intend to buy naturally browse more.

![Daily sessions and daily conversion rates, with the Feb 6–7 tracking gap shaded](plots/03_daily_trend.png)
- **Traffic halved over the period while conversion stayed flat.** Average sessions per day fell from about 8,600 in the first (shifted) month to about 6,000, then about 4,300 in months 3–4. The share of sessions with a purchase stayed at 1.0–1.1% in every month (1.06%, 1.09%, 0.98%, 1.10%). Fewer orders therefore come from fewer visitors, not from a site that converts worse.
- Data quality: there is a tracking outage on Feb 6–7. Daily sessions dropped to about 1,300 against a median of 5,208, and Feb 6 has no add events at all. Exclude these days from any trend or A/B baseline.
- In the last 4 days (from Apr 11) the add-to-cart and purchase rates jump about 1.5×. Adds per cart and the add→purchase rate (21%) are unchanged, so this looks like a real change in demand (for example a promotion) rather than duplicate tracking. It is worth checking against the marketing calendar.

## Aim 2: Search
![Purchase rate by search behaviour, raw and within equal session lengths](plots/04_search_vs_purchase.png)
- Search is a minority behaviour. Only 9.7% of browsing sessions (47,694) contain a search, with 1.48 queries per searching session on average.
- Raw purchase rates are 0.80% for sessions with no search, 2.39% for sessions that searched without clicking, and 5.60% for sessions that searched and clicked a result. Searching sessions are much longer, though (median 2 vs 7–12 events), so I compared sessions of equal length.
- **Search stays associated with buying at equal session length.** At 11–20 events the purchase rates are 2.1% (no search), 3.2% (searched, no click) and 5.9% (searched and clicked). At 21–50 events they are 5.4%, 8.4% and 10.5%. Weighting all groups to the same length mix gives 0.91%, 1.23% and 1.82%, so sessions that click a search result buy about **2× as often**. Search pages themselves count as events, which makes this comparison conservative. It is still observational: shoppers who search may already know what they want.
- Short searching sessions (≤5 events, n = 16,090) almost never buy: 3 purchases in total. These are searches that are abandoned right away.
- Data quality: 7,527 search sessions (13.6%) do not appear in the browsing log at all.

![Outcome of search queries and the position of clicked results](plots/05_search_outcomes.png)
- **78% of queries get no click.** 26% (21,654) have no result list logged, which could mean zero results or missing tracking, and 52% (42,279) return results that nobody clicks. Only 22% lead to a click. Even if the missing result lists are only tracking gaps, at least half of searches that do return results end without a click.
- Clicks drop off quickly with rank: position 1 gets 19% of clicks, the top 5 get 52%, and 23% land beyond position 10. 61% of result lists are 20–25 items long. Ranking quality therefore matters a lot.
- Data quality: 9% of clicked SKUs are not in the logged result list. Only 13% of clicked SKUs (3,382 of 25,541) show a product-detail event in the same session, and 2.9% are bought in that session. The click→product-view link is unreliable, so search-to-purchase attribution should not be built on these IDs until tracking is fixed.

## Aim 3: Products and price
![Share of product views and view-to-cart / view-to-purchase rates by price decile](plots/06_price_bucket.png)
- **Traffic goes to expensive products, and those products convert worst.** Price buckets 8–10 get 63% of all product views (bucket 10 alone gets 25%), while buckets 1–3 get 6%.
- The per-view add-to-cart rate falls steadily from 11.3% in bucket 1 to 1.8% in bucket 10, a factor of 6.4. View-to-purchase falls from 1.79% to 0.26%. Because of their traffic, mid-to-high buckets still produce the most purchased items: bucket 8 has 21% of purchases.
- Data quality: 51.7% of catalog SKUs have no price or category. Those SKUs are hardly ever browsed: 99.99% of product views have a price. However, 10 unpriced SKUs account for 10.4% of purchase events (773), and one of them alone has 607. That looks like a non-product item such as a service, gift card or fee. It is excluded from this plot and should be flagged before any revenue analysis.

![Concentration of views, carts and purchases, and conversion by product popularity](plots/07_popularity.png)
- Demand is concentrated, but less than a typical long tail. Of 25,236 viewed SKUs, the top 1% get 19.6% of views and 16.5% of purchases, and the top 10% get 61.9% of views, 53.0% of adds and 55.7% of purchases. 14% of viewed SKUs were viewed only once.
- **Popular products convert worse per view.** The add rate falls from 7.0% for SKUs viewed once to 2.6% for SKUs with more than 1,000 views. The purchase rate falls from 1.22% to 0.52%. Sales from top products come from volume, not from better conversion.

![View-to-cart rate by price decile and popularity tier](plots/08_price_x_popularity.png)
- **Price, not popularity, is the main driver.** Within each popularity tier the price gradient stays the same: in the 11–100-view tier the add rate goes from 11.2% in bucket 1 to 1.8% in bucket 10. Within a price bucket, popularity changes little: bucket 10 ranges from 2.0% to 1.7% and bucket 8 from 2.6% to 3.3%. Popular products look worse in the previous plot mainly because they are expensive: every priced product with more than 1,000 views is in buckets 7–10. One cell is an outlier (bucket 2 × 101–1,000 views at 15.2%) but rests on only 269 views.
- Price is still only associated with conversion here. Expensive items may be browsed for comparison and bought later or offline, which session-level data cannot see.

## Summary
- **Most shoppers drop out between viewing a product and adding it to the cart.** Only 6.5% of product-viewing sessions add anything, and 40% of sessions view just one product. Sessions that view more products convert much better (purchase rate 0.8% at 1 product vs 4.8% at 10–19), which makes "second product" features such as recommendations and related items the main lever to test.
- **Traffic is concentrated where conversion is lowest.** The top three price deciles get 63% of product views but convert to cart at 1.8–3.3%, compared with 11.3% for the cheapest decile, and this holds at every popularity level. Merchandising and landing pages could expose more mid- and low-price items, and high-price pages need to be checked for friction such as price transparency or financing. The cause is not proven, so an A/B test should come first.
- **Search is associated with about 2× higher purchase rates at equal session length, yet only 9.7% of sessions use it and 78% of queries get no click.** That includes 26% with no result list logged and 52% with results nobody clicks. Better relevance and ranking (52% of clicks land in the top 5) and making search more prominent look like high-value opportunities.
- **Fewer orders come from fewer visitors, not from worse conversion.** Daily sessions fell about 50% over the period while purchase conversion held at about 1.0–1.1%. Planning should focus on acquisition. 79% of carts are also abandoned within the session, so cart-recovery emails or reminders are worth testing.
- **Fix tracking before next quarter's measurement.** There is a Feb 6–7 outage, and remove events use SKU hashes that match nothing. Search clicks rarely link to product views (13%), 14% of purchasing sessions have no add-to-cart, and one unpriced SKU accounts for 8% of purchase events. Each of these currently limits the funnel and search conclusions above.
