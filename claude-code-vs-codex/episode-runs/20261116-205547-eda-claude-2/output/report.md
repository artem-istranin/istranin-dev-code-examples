# EDA report

Data: 3.6 M browsing events in 493,356 sessions, 81,984 search queries and a catalog of 66,386 SKUs, all over about 3 months. I removed 138 exact duplicate browsing rows. A "session" is the provider's 30-minute session id. Conversion is measured per session, in the same session. Code: `analysis.py`, which writes the plots and `results.json`. All findings are associations from observational data.

## Aim 1: Funnel
![Session funnel from all sessions to purchase](plots/a1_funnel.png)
- 66.0% of sessions (325,537) view at least one product, 4.3% (21,252) add to cart and 1.1% (5,185) purchase.
- **The biggest loss is between viewing and adding to cart.** Only 6.5% of sessions with a product view reach an add (a 93.5% drop). After an add, 24.4% of sessions go on to purchase.
- Data quality:
  - 713 of the 5,185 purchasing sessions (13.8%) have no add event in the same session. Their carts were probably filled in an earlier session, so the funnel is not strictly nested and the add→purchase rate is approximate.
  - 773 of 7,438 purchase events (10.4%) are on 10 SKUs that have no price or category and are never viewed. They appear in 737 orders and look like non-product line items (for example shipping or service fees). I excluded them from the product analyses in Aim 3.
  - Remove events can't be used to study cart abandonment: only 25 of the 4,703 SKUs in remove events match any SKU that was viewed, added or purchased.

![Session distribution and conversion by number of distinct products viewed](plots/a1_depth.png)
- Most sessions are shallow. 34% view no product and 40% view exactly one. Single-product sessions add to cart 3.4% of the time and purchase 0.8% of the time.
- Conversion rises steadily with browsing depth. Sessions viewing 5–9 products add 14.6% of the time and purchase 2.9%. Sessions viewing 20+ products add 39.2% and purchase 7.1%. This is an association: shoppers who already intend to buy also browse more.

![Daily sessions and daily conversion rates](plots/a1_daily.png)
- **Traffic halved over the period**, from about 9,550 sessions/day in the first full week to about 4,560/day in the last. Session purchase rate stayed flat at 1.06% (Jan), 1.09% (Feb) and 0.98% (Mar). Fewer purchases therefore came from less traffic, not from worse conversion.
- Data quality: tracking broke on Feb 6–7. There are about 1,300–1,500 sessions/day and 0 add events on Feb 6. These 2 days should be left out of any trend or A/B baseline.
- From Apr 11 the add rate jumps from about 4% to about 7% of sessions and purchases rise to 1.4–2.0%, while product views per session stay the same. This could be a promotion or a tracking change. It is not in the documentation, so I would treat April as non-comparable until someone confirms the cause.

## Aim 2: Search
![Session add and purchase rate by search outcome](plots/a2_search_outcome.png)
- Search is a minority behaviour. 9.7% of browsing sessions (47,694) issue at least one query. Yet those sessions account for about 32% of all purchasing sessions: they purchase 3.4% of the time vs 0.8% for sessions without search.
- Clicking a result is linked to the highest conversion: 18.9% add and 5.6% purchase. "Results shown but no click" sessions do worse: 8.1% add and 2.1% purchase. Overall, 22% of queries get a click (30% of the queries that have a result list).
- Data quality:
  - 26.4% of queries have no result list. Those sessions convert *better* (3.0% purchase) than sessions with results but no click, which suggests a missing list often means a logging gap rather than a true zero-result search. Zero-result rate can't be measured reliably from this data.
  - 13.6% of search sessions (7,527) don't appear in the browsing log at all and are left out of this analysis.

![Purchase rate for search vs no-search sessions within session-length strata](plots/a2_search_strata.png)
- Searchers browse more (median of 8 events vs 2), so I compared sessions of equal length. **Search sessions still purchase about 1.6–2× as often** in every stratum above 10 events: 4.2% vs 2.1% (11–20 events), 9.4% vs 5.3% (21–50) and 18.4% vs 11.5% (51+).
- In very short sessions (1–5 events) searchers almost never buy: 0.02% vs 0.11%. Searches that end the session quickly may be failed searches.
- This is still an association, because purchase intent probably drives both searching and buying. Even so, search users are a high-value segment.

![Distribution of clicked positions in the search result list](plots/a2_click_position.png)
- Clicks are concentrated at the top: 21% go to position 1, 57% to the top 5 and 75% to the top 10. Result lists usually hold about 25 items, so ranking quality in the first 5 slots matters most.
- Data quality: 8.6% of clicked SKUs are not in the logged result list, so the clicked and shown lists are not fully consistent.

## Aim 3: Products and price
![Views, purchases and same-session conversion by price decile](plots/a3_price.png)
- **Attention is skewed towards expensive products.** The most expensive decile gets 25.2% of product views; the cheapest gets 1.6%. The catalog has 10% of SKUs in each decile.
- **The view→add rate falls steadily as price rises**, from 11.3% (decile 1) to 1.8% (decile 10), about 6× lower. As a result, decile 10 makes up only 9.7% of purchases despite 25% of views.
- Add→purchase behaves differently. It peaks in the upper-middle price range at 20–23% (deciles 6–8), compared with 13–16% for the cheapest deciles and 14.8% for decile 10. Deciles 6–8 are over-represented in purchases: 48% of purchases vs 40% of views.
- Data quality: 52% of catalog SKUs have no price. However, nearly all of them are never viewed (only 0.01% of detail views lack a price), so this does not bias the price analysis.

![Demand concentration and add-to-cart rate by SKU popularity](plots/a3_popularity.png)
- Demand is concentrated. Only 25,230 of 66,386 catalog SKUs (38%) are viewed at all, and 3,630 are purchased. The top 10% of viewed SKUs take 62% of views and 56% of purchases.
- Popular SKUs have *lower* add-to-cart rates: 2.9% for SKUs viewed in 500+ sessions vs 7.0% for SKUs viewed once.

![View-to-add rate by price level within popularity band](plots/a3_price_x_popularity.png)
- **The popularity effect is explained by price.** Within each popularity band, the view→add rate is about 9% for cheap, about 4.8% for mid-priced and about 2.4% for expensive SKUs. Within a price level the rate hardly changes across popularity bands; for example, expensive SKUs sit at 2.3–2.4% in all bands. Popular SKUs convert worse because most of them are expensive (1,169 of the 1,586 SKUs with 100+ views).
- Expensive products are therefore often viewed but rarely added. This fits comparison or research browsing, but price alone doesn't prove why.

## Summary
- **The main loss is between viewing and adding to cart.** Only 6.5% of product-viewing sessions add to cart, while 24% of sessions with an add purchase. Also, 74% of sessions view one product or none. The best opportunities are on the product page and in deepening shallow sessions.
- **The traffic mix is drifting towards expensive products that rarely get added.** The top price decile draws 25% of views but has a 1.8% view→add rate, vs 11.3% for the cheapest decile. The weaker conversion of popular products is fully explained by their price. Deciles 6–8 have the best add→purchase rate (20–23%) and supply 48% of purchases.
- **Search users are a small but high-value segment.** They make up 9.7% of sessions but about 32% of purchasing sessions, and buy 1.6–2× as often as non-searchers at the same session length (an association). Clicks concentrate in the top 5 results (57%), so search ranking and visibility are worth investing in.
- **Sessions halved over the quarter while conversion stayed about 1%.** The decline in orders is a traffic and acquisition problem, not an on-site conversion problem.
- **Tracking needs fixing before next quarter's KPIs.** There is a 2-day outage (Feb 6–7), an unexplained conversion jump from Apr 11, unlinkable remove events, 10% of purchase events on non-product SKUs, 26% of queries with no logged results and 14% of search sessions missing from browsing. Each of these distorts funnel and search metrics if not handled.
