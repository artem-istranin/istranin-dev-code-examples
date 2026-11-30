# EDA report

## Aim 1: Funnel

![Daily browsing and search coverage, sample size, and sensitivity to the February gap](plots/01_coverage.png)

- The observed window is **15 January–15 April 2019** (provider-shifted dates, partial boundary days): **3,598,556 browsing events** after removing **138 exact duplicates**, **493,356 browsing sessions**, and **81,984 searches**. Another **7,527 sessions** appear only in search, giving **500,883 observed sessions**. These are sessions, not identifiable unique shoppers. Reproduce all figures and this report with `python eda.py`; `metrics.json` retains the aggregates.
- Coverage is uneven: browsing sessions fall from **6,216 on 5 February to 1,534 on 6 February and 1,260 on 7 February**; search has **0 rows on 4 and 6 February**. This may reflect tracking or availability problems, so do not interpret the dip as demand loss. Excluding 3–7 February leaves view-to-add at **3.54% versus 3.54%**, and the search purchase-rate ratio at **4.32× versus 4.32×**; the main findings persist.

![Chronologically ordered session and same-product funnels](plots/02_funnel.png)

- At session level, **325,537/493,356 (65.98%)** have a product detail, **19,486** subsequently add a product, and **3,990** subsequently purchase. Only **5.99%** of detail sessions advance to a later add; **20.48%** of those advance to purchase. Products can differ across this session-level path.
- Requiring the **same SKU in the same session**, **711,230 viewed pairs → 25,150 later adds → 4,529 later purchases**. **686,080 (96.46%)** have no later recorded add, and **20,621 (81.99%)** of ordered adds have no later purchase. Product evaluation and the transition to cart are the largest observed opportunity; this is recorded attrition, not proof of permanent abandonment.
- Overall, **5,185/493,356 sessions (1.05%)** contain a tracked purchase, versus **0.81%** completing the ordered session funnel. Deduplicated product actions and strictly increasing timestamps define these paths; generic pageviews do not count as extra product views, and purchases in later sessions are not linked.

![Purchase path completeness and missing catalog prices by action](plots/03_tracking_limits.png)

- Only **4,529/7,179 purchased session–SKU pairs (63.1%)** have a complete detail–add–purchase chain; **1,617 (22.5%)** have neither a detail nor an add. Prior-session carts, alternative paths and incomplete tracking cannot be distinguished; funnel loss should not be presented as a verified checkout abandonment rate.
- Missing price is highly selective: **773/7,438 purchase events (10.39%)** and **30,786/30,808 remove events (99.93%)**, versus **0.01%** of detail events. The top two purchased SKUs contribute **607 and 157 purchase events** but have no detail/add events or price metadata. Audit these identifiers before using raw best-seller rankings or remove counts for merchandising; no order IDs, quantities or revenue validate those interpretations. Requiring known-price purchases changes buying sessions only from **5,185 to 5,179** (both **1.05%**), so the main damage is to product attribution.

## Aim 2: Search

![Search frequency, recorded click incidence, and search payload quality](plots/04_search_usage.png)

- Search is recorded in **55,221/500,883 observed sessions (11.02%)**. **40,677/55,221 (73.7%)** issue one query, while **14,544 (26.3%)** issue at least two. Search is usually brief, but repeat querying is common enough to investigate.
- **18,074/81,984 queries (22.05%)** have a recorded click; this rises to **29.92%** among queries with a result list. **21,654 queries (26.41%)** have a missing result payload and **0** have an explicit empty list. A zero-result rate cannot be established from these blanks; no recorded click also does not prove dissatisfaction.
- **1,845/18,074 clicked queries (10.21%)** include a SKU absent from the recorded results, and **4,669 queries** repeat clicked SKUs. Use query-level click incidence, not raw click-list length, and validate result/click linkage before diagnosing ranking quality. **731 clicked queries (4.04%)** precede a same-session purchase of a clicked SKU (**701** also match a shown SKU); query time is known, click time is not, and multiple queries can precede the same purchase.

![Purchase rates by search engagement and over full calendar weeks](plots/05_search_purchase.png)

- Among sessions with browsing records, searching is **associated with 4.32× the purchase rate**: **1,639/47,694 (3.44%)**, versus **3,546/445,662 (0.80%)** without search. The association appears in all **12 full calendar weeks**; test improvements to search rather than claiming that search causes this uplift.
- Search sessions with a recorded click purchase at **5.60% (868/15,494)**, versus **2.39% (771/32,200)** without a recorded click. These groups may differ in intent and time spent; this is not the effect of generating a click.
- Timing and missing coverage narrow the interpretation: **1,506/47,694 (3.16%)** have a purchase after the first query, while **137** have their first purchase before search. Counting all **55,221 search sessions**, including those with no browsing records, gives **2.97%** with a recorded purchase (**3.73×** the no-search rate); unmatched sessions are not verified nonbuyers. The positive association survives these descriptive checks, but neither comparison is causal.

## Aim 3: Products and price

![Price-bucket exposure and subsequent same-product add and purchase rates](plots/06_price.png)

- The most expensive bucket has **179,502 viewed session–SKU pairs**, versus **11,476** in the cheapest. Buckets **8–10** account for **62.8% of known-price views** but only **44.5% of subsequent view-linked purchases**: attention is disproportionately concentrated on expensive products.
- Bucket **1** has **11.26%** later-add and **1.78%** later-purchase rates (**1,292 and 204 / 11,476 views**); bucket **10** has **1.74%** and **0.26%** (**3,123 and 461 / 179,502 views**). Higher price is associated with lower conversion, suggesting a useful segment for investigating product information, affordability and buying friction; this does not establish that discounting would improve outcomes.
- These are **view-conditioned, same-session outcomes**, not sales divided by unrelated view totals. Only **98 viewed pairs** lack price, but **10.39% of all purchase events** do; those purchase events cannot be assigned to a price tier. Buckets **1–10** are ordinal, so revenue and price elasticity cannot be calculated.

![Price-tier conversion within the three largest anonymized category groups](plots/07_price_categories.png)

- The three largest first-level category hashes cover **99.21%** of known-price views. Low-tier versus high-tier purchase rates are **1.62% versus 0.56%** in Category A, **1.18% versus 0.27%** in B, and **0.74% versus 0.53%** in C. The high-price gap is therefore not solely a difference between these broad categories.
- Category C is not monotonic: middle-tier purchase conversion is **0.84%**, versus **0.74%** for its low tier. Its low-tier denominator is only **4,342 views**, versus **88,561** in the middle. Broad-category stratification does not control individual product mix, availability or shopper intent; prioritize experiments by segment rather than making a universal price claim.

![Earlier popularity compared with later reach, add rates, purchases, and within-price conversion](plots/08_popularity.png)

- Popularity is measured **before** the evaluated outcomes: rank **18,258 SKUs** by viewing sessions in the first **30 days**, then assess **412,524 viewed pairs** over the remaining approximately **60 days**. The top **1,826 SKUs (10%)** attract **42.7% of later views** and **37.5% of later view-linked purchases**, supporting their importance for reach.
- Earlier popularity is not uniformly associated with higher conversion: the top group records **2.80% adds** and **0.60% purchases (1,057/176,233)**, versus **5.22%** and **0.90% (398/44,303)** for the bottom half. Price buckets **8–10** account for **74.9%** of top-group views but **30.8%** of bottom-group views; within buckets **5–10** (each group has at least **3,000 views** per bucket), the purchase-rate ordering changes. Popularity alone is an incomplete merchandising signal; newly viewed products are not necessarily newly listed products.

## Summary

![Five planning priorities with their numerical evidence and denominators](plots/09_summary.png)

- **Investigate the product-to-cart transition first:** **96.46%** of viewed session–SKU pairs have no later add; **81.99%** of ordered adds have no later purchase. These are priorities for diagnosis, not verified recoverable sales.
- **Prioritize testing search improvements:** purchase incidence is **3.44% with search versus 0.80% without** among browsing sessions. The strong association warrants experimentation, not a causal uplift forecast.
- **Investigate high-price conversion barriers:** the cheapest versus most expensive bucket purchases at **1.78% versus 0.26%** after a view. Ordinal buckets and observational data do not support a discount or revenue forecast.
- **Use popularity for reach, alongside price and conversion:** the prior top **10%** attracts **42.7%** of later views but purchases at **0.60%**, versus **0.90%** for the bottom half; **74.9% versus 30.8%** of their views are in expensive buckets.
- **Repair purchase and catalog linkage before setting abandonment or sales targets:** **36.9%** of purchased session–SKU pairs lack a complete recorded path and **10.39%** of purchase events lack price.
