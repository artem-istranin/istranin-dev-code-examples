# EDA report

## Aim 1: Funnel

![Ordered session and same-product funnels](plots/funnel.png)

- Of **493,356 browsing sessions**, 325,537 (66.0%) contain a product detail and 5,185 (1.05%) contain a purchase. Counts describe sessions, not unique shoppers or orders. The window spans 91 shifted UTC calendar dates, with partial boundary dates; it cannot establish real-world seasonality.
- The largest observed drop is **detail → add**: only 19,486/325,537 (6.0%) sessions have a later add, leaving 306,051 (94.0%) without that next recorded step. Of those progressing to an add, 3,990 (20.5%) subsequently purchase; 15,496 (79.5%) do not record a later purchase in the session. Product-to-cart progression is the largest opportunity to investigate, but these are observed gaps, not verified abandonment.
- Requiring the **same SKU** gives 25,150/711,230 (3.54%) viewed session-product pairs progressing to add, then 4,529/25,150 (18.0%) to purchase. The session funnel permits different products across stages. Only detail actions define product views; 138 exact duplicate rows are removed, and strictly later timestamps produce the same session funnel.

![Missing funnel steps and catalog price coverage](plots/tracking_quality.png)

- **1,195/5,185 purchasing sessions (23.0%) lack a complete recorded detail → add → purchase path**. 713 (13.8%) have no add anywhere and 887 (17.1%) have no detail; these groups overlap. Same-product gaps are larger: 2,375/7,179 purchased pairs (33.1%) have no detail. Earlier-session carts and incomplete tracking are possible explanations; checkout/payment losses cannot be isolated with these fields.
- Catalog joins have **0 unmatched product-event SKUs**, but prices are absent for 34,348/66,386 catalog SKUs (51.7%), including 773/7,438 purchase events (10.4%). Missing price affects only 0.013% of detail events but 99.93% of removes. Price results therefore describe observed viewed products; raw remove counts cannot reliably measure cart abandonment by price.

## Aim 2: Search

![Search adoption, query intensity, and logging coverage](plots/search_usage.png)

- Search appears in **55,221/500,883 sessions observed in either file (11.0%)**. Its 81,984 queries average 1.48 per search session; 40,677 (73.7%) search sessions issue only 1 query.
- **18,074/81,984 query records (22.0%) contain a clicked SKU**. Result lists are blank for 21,654 queries (26.4%), while 0 explicit empty lists occur. Blank does not distinguish zero results from missing tracking, so this is a recorded-click rate, and no defensible zero-results rate can be calculated.
- **7,527/55,221 search sessions (13.6%) have no browsing records**. Purchase comparisons below use the 47,694 matched search sessions; search-only outcomes remain unknown, rather than being coded as non-purchases.
- List consistency limits ranking diagnostics: 1,822/18,051 queries with both lists (10.1%) contain a click outside the returned list. There are also 13,295 repeated clicked-SKU entries among 39,146 entries. Using query-level click presence avoids repeat inflation; attributing clicks to result positions would need better logging.

![Purchase association with search and recorded clicks](plots/search_purchase.png)

- **Recorded-search sessions purchase at 3.44% (1,639/47,694), versus 0.80% (3,546/445,662) without recorded search: 4.32× the rate.** Search accounts for 9.67% of browsing sessions but 31.6% of purchasing sessions. The association persists across all 12 complete weeks, with weekly rate ratios 3.82–4.94×.
- Temporal ordering weakens a simple attribution claim: 137/1,639 search buyers (8.4%) first purchase **before** their first search. Restricting the outcome to first purchase at/after first search leaves 1,502/47,694 sessions (3.15%). Higher purchase intent and more opportunity to search remain alternative explanations.
- Within matched search sessions, those with recorded clicks purchase at 5.60% (868/15,494), versus 2.39% (771/32,200) without recorded clicks. This supports testing search usability and relevance; it does not show that clicking causes purchase, particularly without click timestamps.

## Aim 3: Products and price

![Viewed-product exposure and conversion by price bucket](plots/price.png)

- **Price buckets 8–10 receive 446,671/711,132 priced viewed pairs (62.8%)**, versus 44,868 (6.3%) in buckets 1–3. Rates use distinct session-SKU detail views, so repeated pageviews do not inflate exposure; 98 viewed pairs with unknown price are excluded.
- Lower price is associated with higher conversion: bucket 1 has **11.26% add** (1,292/11,476) and **1.78% purchase** (204/11,476) rates; bucket 10 has **1.74% add** (3,123/179,502) and **0.26% purchase** (461/179,502) rates. Outcomes require the same SKU at/after the view; purchase does not require an observed add. Buckets are ordinal, so this does not estimate revenue or price elasticity.
- Generalization is limited: 2,375/7,179 purchased session-SKU pairs (33.1%) have no observed detail, and 773/7,438 purchase events (10.4%) lack price. The curves describe conversion of tracked views, not the price distribution of all purchases.

![Price conversion standardized to a common category mix](plots/price_categories.png)

- The relationship persists in **24 comparable category hierarchies**, covering 448,399/711,132 priced viewed pairs (63.1%). Reweighting each price band to the same category mix gives add rates of **8.39%** in buckets 1–3 versus **2.85%** in 8–10, and purchase rates of **1.34% versus 0.61%**. Each included category has at least 100 viewed pairs in each of the 3 bands.
- The crude all-priced purchase rates are 1.40% versus 0.47%. The standardized comparison covers only 63.1% of views and retains differences in shoppers, products and availability; it supports testing affordable-product discovery, not concluding that reducing prices would increase conversion.

![Later outcomes by popularity measured in the earlier period](plots/popularity.png)

- Ranking 20,330 SKUs by distinct viewing sessions before 1 March and evaluating sessions from 1 March onward, the **historical top 10% of SKUs (2,033 products)** receive 126,895/281,825 later viewed pairs (45.0%) and 752/1,898 viewed-pair purchases (39.6%). Popularity is fixed before evaluation; 12 sessions crossing the split are excluded from ranking, and dates are shifted.
- Popularity is **not associated with higher per-view conversion** in this comparison: the top 10% has 2.89% add and 0.59% purchase rates (752/126,895 purchases), versus 5.16% and 0.89% for the historical bottom 50% (264/29,532 purchases). Less-viewed products warrant discovery tests alongside popular products.
- Price mix is a plausible contributor: buckets 8–10 make up 70.8% of top-10% later views versus 33.2% for the bottom 50%. These groups have different exposure and product mixes; the 0.89% bottom-half purchase rate is conditional on receiving a later view, not evidence that promoting every low-popularity SKU will work.

## Summary

![Business priorities and the numerical evidence behind them](plots/summary.png)

- **Prioritize product-to-cart experiments and repair funnel measurement:** only 6.0% of viewing sessions progress to add, then 20.5% to purchase. However, 23.0% of purchasing sessions lack a complete recorded path, so validate tracking before sizing recoverable losses.
- **Test search usability and relevance:** recorded-search sessions purchase at 3.44% versus 0.80% without recorded search (4.32×). First purchase at/after search occurs in 3.15% of search sessions; higher intent could explain the association, so evaluate changes experimentally.
- **Test affordable-product discovery:** at a common category mix, purchase rates are 1.34% in buckets 1–3 versus 0.61% in 8–10. This comparison covers 24 categories and 63.1% of priced views; it is not evidence for a blanket price cut.
- **Balance popularity with conversion in discovery tests:** the historical top 10% captures 45.0% of later views but purchases at 0.59% per view versus 0.89% for the bottom 50%. Their high-price view shares differ (70.8% versus 33.2%), so account for product and price mix when evaluating recommendations.
