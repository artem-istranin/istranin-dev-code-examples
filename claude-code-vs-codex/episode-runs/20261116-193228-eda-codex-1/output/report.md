# EDA report

## Aim 1: Funnel

![Ordered session funnel and step retention](plots/01_funnel.png)

- **The largest observed loss is before adding to cart:** only 19,486 of 325,537 product-viewing sessions add later (5.99%); 306,051 (94.01%) have no later add. Product discovery, product-page clarity, availability and add usability are priorities to investigate.
- After an ordered view and add, 3,990/19,486 sessions buy (20.48%); 15,496 (79.52%) have no subsequent recorded purchase. This identifies a second friction point, but there is no checkout-stage instrumentation to locate it further.
- Of 493,356 browsing sessions, 65.98% reach a product detail. Overall, 5,185 sessions have a purchase (1.05%), versus 3,990 (0.81%) completing the ordered funnel. These are **session rates, not shopper or order counts**; the shifted window runs January 15–April 15, with partial edge dates.

![Purchase-path completeness and product metadata quality](plots/02_tracking_limits.png)

- **Do not interpret all missing funnel stages as abandonment:** 1,195/5,185 buyers (23.0%) lack a complete ordered path. This includes 516 with neither view nor add, 371 with no view, 197 with no add, and 111 with all stages but no ordered path. Prior-session carts and missing tracking are possible explanations, not proven causes.
- Removal counts are unsuitable as an abandonment KPI: 30,808 events collapse to 8,503 session–SKU pairs, and 99.93% of remove events reference SKUs without price metadata. Purchase metadata is also incomplete (10.39% of purchase events lack a price).
- The funnel removes 138 exact duplicate rows from 3,598,694, counts each session once per stage, and uses `product_action` so paired pageview/detail events do not double-count viewers. Strict timestamp ordering gives the same 3,990 completed sessions; requiring the **same product** at every stage gives 3,824. Only 29 sessions violate the documented 30-minute inter-event gap; supplied session IDs are retained.

![Daily tracking gaps and exclusion sensitivity](plots/03_time_quality.png)

- **Audit early-February collection or site availability:** February 4 and 6 have zero recorded searches. February 6 has 1,523 browsing sessions but just 75 viewers, zero adders and three buyers. These simultaneous anomalies make behavioral interpretations of those dates unreliable; the data does not identify their cause.
- The principal findings survive exclusion of February 3–7 and the two partial edge dates: 466,439 sessions remain; view→add is 5.99% versus 5.99%, and ordered add→purchase is 20.49% versus 20.48%. Search/no-search purchase rates remain 3.43% / 0.79%.

## Aim 2: Search

![Search usage, linkage, result-list completeness and query click rates](plots/04_search_usage.png)

- Search appears in 55,221 sessions and 81,984 queries (1.48 queries/session); 40,677 sessions (73.7%) issue only one query. However, 7,527 search sessions (13.6%) have **no browsing record**, so their purchase outcomes are unknown and they are excluded from conversion comparisons.
- 18,074/81,984 queries have at least one recorded click (22.05%). The 21,654 blank result lists (26.41%) are **not established zero-result searches**: there are zero explicitly empty lists and 23 blank-list queries still have clicks. Do not use 26.41% as a search-failure KPI.
- Queries with 6–10 recorded results have a 41.11% recorded click rate, versus 25.45% for 21+ results. This is associated with result-set size, not evidence that shortening results improves search: query intent and result relevance differ. Repeated clicks collapse from 39,146 entries to 25,851 distinct query–SKU pairs; 2,460 (9.52%) are not in the recorded results, limiting ranking analysis.
- Recorded query click rate changes from 10.97% in January 15–28 to 25.96% thereafter. This unexplained change may reflect behavior or instrumentation; establish the cause before treating the aggregate click rate as a stable baseline.

![Search–purchase association overall and within product-view activity bands](plots/05_search_purchase.png)

- **Search is associated with buying:** 1,639/47,694 matched search sessions buy (3.44%), versus 3,546/445,662 without recorded search (0.80%; 4.32×). Search occurs in 9.67% of browsing sessions; prioritize a controlled search experiment rather than treating this difference as incremental lift.
- Search sessions with a recorded click buy at 5.60%, versus 2.39% without a recorded click. Median event counts are 12 and 7, versus 2 without search: these cohorts differ in engagement and likely intent.
- The association persists within activity bands: with one distinct viewed SKU, search/no-search buying rates are 4.28% / 0.64%; with 10+ SKUs, 8.67% / 4.14%. These bands use full-session activity and do not remove selection bias. Timing also matters: 137 of 1,639 search buyers (8.4%) first buy **before** searching; restricting to first purchases after first search yields 1,502/47,694 = 3.15%. Click timestamps are unavailable, so a purchase cannot be attributed to a particular click.

## Aim 3: Products and price

![Price-bucket exposure and same-product outcomes, including category standardization](plots/06_price.png)

- **Higher prices are associated with lower conversion after a product view:** bucket 1 has 11.26% adding and 1.78% buying, versus 1.74% and 0.26% in bucket 10. Denominators are 11,476 and 179,502 distinct viewed session–SKU pairs; a later purchase need not have a recorded intervening add.
- Buckets 8–10 account for 446,671/711,230 viewed pairs (62.8%), making high-price product experiences a substantial opportunity to investigate. The price association persists after standardizing to a common mix of the three largest categories (99.2% of views): purchase rates are 1.57% in bucket 1 versus 0.26% in bucket 10. Category mix alone does not explain the difference, but product characteristics and shopper intent remain uncontrolled; this does **not** estimate price elasticity or justify blanket discounts.
- Missing prices affect 34,348/66,386 catalog SKUs, but just 98/711,230 viewed pairs (0.014%); those 98 are excluded from price curves. The bigger scope limit is missing product-view histories: the view→purchase analysis captures 4,733/7,179 purchased session–SKU pairs (65.9%). Results describe tracked product-view journeys, not all sales, revenue or profit.

![Product popularity concentration and later-period outcome rates](plots/07_popularity.png)

- Demand is concentrated: the full-window top 10% of viewed SKUs (253 + 2,271 products) account for 61.9% of viewed pairs, 52.7% of subsequent adds and 56.5% of subsequent purchases. This makes popular-product availability important, but exposure share is not a conversion rate.
- To separate popularity measurement from outcomes, rank 22,141 products on January 15–March 15 views, then evaluate March 16–April 14. The earlier top 1% account for 11.3% of later viewed pairs, but add at 2.66% and buy at 0.54%, versus 4.35% and 0.77% for the earlier remaining 90%. These are exposure-weighted rates over 19,475 and 80,489 viewed pairs; popularity does not imply a higher probability of buying.
- Standardizing the historical groups to a common price mix within shared buckets 5–10 narrows the difference: top-1% versus remaining-90% purchase rates are 0.55% / 0.65%, and add rates are 2.69% / 3.21%. Test merchandising using conversion and business value alongside popularity; category, availability and intent differences remain unmeasured confounders.

## Summary

![Four quantified planning priorities](plots/08_summary.png)

- **Prioritize product-view→cart friction:** only 5.99% progress; ordered cart→purchase retention is 20.48%. Investigate both steps, starting with the much larger pre-cart loss.
- **Test search improvements:** matched search sessions buy at 3.44% versus 0.80% without recorded search. The association identifies a promising area for experimentation, not a demonstrated causal lift.
- **Investigate expensive-product purchase barriers:** same-product purchase rates are 0.26% in the highest price bucket versus 1.78% in the lowest. Diagnose product and shopper differences before changing prices.
- **Use more than popularity in merchandising:** the earlier top 1% buy at 0.54% in the later period, versus 0.77% for the earlier remaining 90%; measure conversion as well as exposure.
