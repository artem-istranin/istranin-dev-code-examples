# EDA report

## Aim 1: Funnel

![Session funnel and stage-to-stage progression](plots/01_funnel.png)

- The analysis covers **493,356 browsing sessions** and 3,598,556 distinct events after removing 138 exact duplicates. Dates run from 15 January to 15 April 2019 but were shifted by the provider; sessions are not unique shoppers, and purchase events are not verified orders.
- **The largest observed loss is view → cart:** only 18,817 of 325,537 product-viewing sessions (5.78%) subsequently add the same product. The other 306,720 (94.22%) have no such linked add. Prioritize research on product evaluation and cart entry; these events cannot identify the reason for leaving.
- Of those 18,817 linked cart sessions, 3,824 (20.32%) later buy the same product; 14,993 (79.68%) do not complete that tracked path. The full ordered funnel reaches 0.78% of all browsing sessions. Requiring strictly increasing timestamps leaves the same 3,824 completions.

![Purchase-path completeness and price coverage by event type](plots/02_tracking_quality.png)

- **Observed buying is broader than the reconstructed funnel:** 5,185 sessions (1.05%) record a purchase, but 1,361 (26.2%) lack a complete same-product view → add → purchase path. Of these, 640 have a linked add → purchase, 107 have a linked view → purchase without a linked add, and 614 have neither prior linked step. Saved carts, alternate paths, and missing tracking are possible explanations; this gap is not proven abandonment.
- Missing price is highly selective: 34,348 of 66,386 catalog SKUs (51.7%) lack a price, yet prices cover 99.99% of detail events and only 89.61% of purchase events. Price-based findings therefore describe the observable, priced subset.
- Cart removals cannot reliably explain the loss: 30,786 of 30,808 remove events (99.93%) lack price, and only 25 follow a recorded add for the same SKU in the same session. Audit removal identifiers and cross-event linkage before using remove counts as an abandonment KPI.

## Aim 2: Search

![Search session coverage and query click recording](plots/03_search_usage.png)

- Search appears in **55,221 of 500,883 observed session IDs (11.0%)**, with 81,984 queries. 40,677 search sessions (73.7%) issue one query; the mean is 1.48. The 7,527 search-only sessions (13.6%) have no matching browsing outcomes and are excluded from the buying comparison below.
- 18,074 queries (22.0%) have a recorded click. Among the 60,330 queries with nonempty result lists, 18,051 (29.92%) have a click. **The 21,654 blank result lists (26.4%) are unknown, not proven zero-result searches**; 23 even have recorded clicks.
- 1,822 of 18,051 clicked queries with known result lists (10.1%) contain an off-list clicked SKU. With lists capped at 25 items and no click timestamps, reconcile result/click coverage before assessing search ranking or attributing purchases to particular clicks.

![Recorded purchase rates by search use, with monthly comparison](plots/04_search_purchase.png)

- **Search is associated with more buying:** 1,639 of 47,694 browsing-matched search sessions purchase (3.44%), versus 3,546 of 445,662 sessions without recorded search (0.80%), a 4.32× ratio. The association also appears in all 4 calendar bins; January and April are partial shifted months.
- Purchase rates are 2.39% with search but no recorded click (771/32,200) and 5.60% with a recorded search click (868/15,494). Median browsing spans rise from 0.18 minutes without search to 2.43 and 5.02 minutes in these groups, consistent with different engagement or intent; the rate differences do not establish search-driven lift.
- In 1,502 of 1,639 search-buyer sessions (91.6%), the first recorded purchase follows the first query; in 137 it precedes or coincides with it. Temporal order supports testing search improvements, but whole-session click grouping and absent click timestamps prevent causal attribution.

## Aim 3: Products and price

![View-to-add and view-to-purchase rates by price bucket](plots/05_price_conversion.png)

- **Higher price is associated with less cart entry:** the cheapest bucket has 11.26% view → add conversion (1,292/11,476 session–SKU pairs), versus 1.74% (3,123/179,502) in the priciest bucket. Later same-product purchase rates are 1.78% and 0.26%, respectively; repeated views count once per session and SKU.
- Aligning category mix preserves the pattern: cheapest versus priciest add rates are 10.21% versus 1.66%, and purchase rates are 1.57% versus 0.26%. This uses 3 top-level categories covering 99.2% of priced views. Investigate higher-price purchase friction, but do not infer a discount effect or revenue impact from catalog quantile ranks.
- Price analysis excludes only 98 of 711,230 viewed pairs (0.014%) for missing price, but **2,446 of 7,179 purchased pairs (34.1%) have no earlier same-session detail view** and cannot enter a view-based conversion cohort. These rates describe tracked view-to-action behavior, not every purchase.

![Future conversion by earlier product popularity and price mix](plots/06_popularity.png)

- Popularity is measured before outcomes: viewing sessions on 15 January–13 February define groups, and 14 February–15 April supplies 414,658 priced evaluation pairs. The high-popularity group (>35 early viewing sessions) contains 1,797 of 18,210 earlier-viewed SKUs (9.9%) but attracts 42.3% of subsequent priced view pairs. This supports prioritizing availability and product-page quality for those high-traffic items.
- Raw conversion favors low over high early popularity: add rates are 5.12% versus 2.81%, and purchase rates are 0.89% versus 0.60%. **After aligning price mix, that gap nearly disappears:** adds are 3.55% versus 3.56%, and purchases 0.65% versus 0.66%. Popularity is useful for locating demand, but these descriptive rates do not establish an independent conversion advantage.

## Summary

![Numerical evidence for the five planning priorities](plots/07_summary.png)

- Prioritize product-to-cart research: **94.22%** of product-viewing sessions never record a later add for the same product; only **5.78%** progress.
- Test search improvements: purchase rates are **3.44% with search versus 0.80% without** (4.32×), an association worth testing rather than a proven lift.
- Investigate higher-price buying friction: category-standardized purchase rates are **1.57% in the cheapest bucket versus 0.26% in the priciest**; this does not establish that discounting would improve outcomes.
- Avoid judging product conversion by popularity alone: after aligning price mix, low- and high-popularity purchase rates are **0.65% and 0.66%**.
- Improve event linkage before setting funnel targets: **26.2% of buyer sessions** lack a complete tracked same-product funnel, so linked-funnel completion understates observed buying.

Reproduce with `python analysis.py` from this directory; it reads only local `data/` files and regenerates this report, `plots/`, and auditable aggregates in `analysis_tables/`. Figure generation is in `render_report.py`.
