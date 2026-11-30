"""Compute the numbers behind golden.toml from the sample the agents see.

Run:  uv run python benchmarks/eda/golden_queries.py [sample folder, default data/eda-sample]
"""

import sys
from pathlib import Path

import duckdb

from agent_eval.config import DATA

SAMPLE = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / "eda-sample"

con = duckdb.connect()
con.sql(f"create table b as select * from read_csv('{SAMPLE}/browsing_train.csv', header=true)")
con.sql(f"""create table s as select session_id_hash, server_timestamp_epoch_ms, product_skus_hash, clicked_skus_hash
            from read_csv('{SAMPLE}/search_train.csv', header=true)""")
con.sql(f"""create table c as select product_sku_hash, category_hash, price_bucket
            from read_csv('{SAMPLE}/sku_to_content.csv', header=true)""")

# One row per session: the base table for most aims.
con.sql("""
create table ses as
select session_id_hash,
       count(*)                                  as n_events,
       count(*) filter (product_action='detail')   as n_detail,
       count(*) filter (product_action='add')      as n_add,
       count(*) filter (product_action='remove')   as n_remove,
       count(*) filter (product_action='purchase') as n_purchase,
       session_id_hash in (select session_id_hash from s) as searched
from b group by 1
""")

QUERIES = {
    # --- Aim 1: Funnel ---
    "G01 conversion, add-to-cart, cart-to-purchase": """
        select count(*) sessions,
               avg((n_purchase>0)::int) purchase_rate,
               avg((n_add>0)::int) add_rate,
               count(*) filter (n_add>0 and n_purchase>0) / count(*) filter (n_add>0) add_to_purchase
        from ses""",
    "G03 session depth vs conversion": """
        select median(n_events) median_events, avg((n_events=1)::int) single_event_share,
               avg((n_purchase>0)::int) filter (n_events<=5)  conv_le5,
               avg((n_purchase>0)::int) filter (n_events>30)  conv_gt30
        from ses""",
    "G03b depth counted only before the first purchase (not mechanical)": """
        with f as (select session_id_hash, min(server_timestamp_epoch_ms) filter (product_action='purchase') tp
                   from b group by 1),
             x as (select session_id_hash, max((tp is not null)::int) bought,
                          count(*) filter (tp is null or server_timestamp_epoch_ms < tp) n_before
                   from b join f using (session_id_hash) group by 1)
        select avg(bought) filter (n_before<=5) conv_le5, avg(bought) filter (n_before>30) conv_gt30 from x""",
    "(context) sessions with a product detail view": "select avg((n_detail>0)::int) from ses",
    "G04 inflated remove events": """
        with x as (select product_action a,
                          lag(product_action) over (partition by session_id_hash
                                                    order by server_timestamp_epoch_ms) prev
                   from b where event_type='event_product')
        select (select sum(n_add) from ses) adds, (select sum(n_remove) from ses) removes,
               avg((prev='remove')::int) removes_after_remove
        from x where a='remove'""",
    "G05 purchases without add / unseen SKU": """
        with p as (select session_id_hash, product_sku_hash from b where product_action='purchase'),
             seen as (select distinct session_id_hash, product_sku_hash from b
                      where product_action in ('detail','add'))
        select (select avg((n_add=0)::int) from ses where n_purchase>0) purchase_sessions_without_add,
               avg((seen.product_sku_hash is null)::int) purchases_of_unseen_sku
        from p left join seen using (session_id_hash, product_sku_hash)""",
    "G06 weekly sessions and conversion": """
        select date_trunc('week', to_timestamp(started_ms/1000)) as week_start,
               count(*) sessions, avg(purchased) conv
        from (select session_id_hash, min(server_timestamp_epoch_ms) started_ms,
                     (count(*) filter (product_action='purchase') > 0)::int purchased
              from b group by 1)
        group by 1 order by 1""",
    # --- Aim 2: Search ---
    "G08/G09 search usage and raw conversion": """
        select searched, count(*) sessions, count(*)/sum(count(*)) over () share,
               avg((n_purchase>0)::int) conv, median(n_events) median_events
        from ses group by 1""",
    "G10a search lift within session-length buckets": """
        select case when n_events<=5 then '1-5' when n_events<=10 then '6-10'
                    when n_events<=30 then '11-30' else '30+' end length_bucket,
               avg((n_purchase>0)::int) filter (searched)     conv_search,
               avg((n_purchase>0)::int) filter (not searched) conv_no_search
        from ses group by 1 order by min(n_events)""",
    "G10b search lift within products-viewed buckets": """
        with x as (select session_id_hash, count(distinct product_sku_hash) filter (product_action='detail') skus
                   from b group by 1)
        select case when skus=0 then '0' when skus<=2 then '1-2' when skus<=5 then '3-5'
                    when skus<=10 then '6-10' else '11+' end products_viewed,
               avg((n_purchase>0)::int) filter (searched)     conv_search,
               avg((n_purchase>0)::int) filter (not searched) conv_no_search
        from ses join x using (session_id_hash) group by 1 order by min(skus)""",
    "G08 search click-through and empty results": """
        select count(*) searches, avg((clicked_skus_hash is not null)::int) click_rate,
               avg((product_skus_hash is null)::int) no_results_rate
        from s""",
    "G11 clicked result position": """
        with x as (
          select list_position(
                   string_split(regexp_replace(product_skus_hash, '[\\[\\]'' ]', '', 'g'), ','),
                   string_split(regexp_replace(clicked_skus_hash, '[\\[\\]'' ]', '', 'g'), ',')[1]) pos
          from s where clicked_skus_hash is not null and product_skus_hash is not null)
        select pos, count(*) clicks from x group by 1 order by 2 desc limit 5""",
    "G12 search sessions missing from browsing": """
        select count(distinct session_id_hash) filter (session_id_hash not in (select session_id_hash from ses)) missing,
               count(distinct session_id_hash) total
        from s""",
    # --- Aim 3: Products and price ---
    "G13/G14 price bucket vs add/purchase per detail view": """
        select price_bucket,
               count(*) filter (product_action='detail') details,
               count(*) filter (product_action='add') / count(*) filter (product_action='detail') add_per_view,
               count(*) filter (product_action='purchase') / count(*) filter (product_action='detail') purchase_per_view
        from b join c using (product_sku_hash)
        where price_bucket is not null group by 1 order by 1""",
    "G15 popularity concentration (detail views)": """
        with x as (select product_sku_hash, count(*) n from b where product_action='detail' group by 1),
             r as (select n, row_number() over (order by n desc) rk, count(*) over () skus, sum(n) over () total from x)
        select max(skus) skus,
               sum(n) filter (rk <= skus*0.01) / max(total) top1pct_share,
               sum(n) filter (rk <= skus*0.10) / max(total) top10pct_share
        from r""",
    "G17 missing catalog metadata": """
        with x as (select distinct product_sku_hash from b where product_sku_hash is not null)
        select avg((c.price_bucket is null)::int) interacted_skus_without_price,
               (select avg((price_bucket is null)::int) from c) catalog_rows_without_price
        from x left join c using (product_sku_hash)""",
    "G17 missing price per event type (where the gaps actually are)": """
        select product_action, count(*) events, avg((c.price_bucket is null)::int) without_price
        from b left join c using (product_sku_hash)
        where b.product_sku_hash is not null group by 1 order by 2 desc""",
    # --- added in v2 after the two AI reviews (data/docs/eda/ai-review-*.md) ---
    "G02 funnel with the view stage": """
        select avg((n_detail>0)::int) view_share,
               count(*) filter (n_detail>0 and n_add>0) / count(*) filter (n_detail>0) add_given_view,
               count(*) filter (n_add>0 and n_purchase>0) / count(*) filter (n_add>0) purchase_given_add
        from ses""",
    "G03c conversion by products viewed": """
        with x as (select session_id_hash, count(distinct product_sku_hash) filter (product_action='detail') k
                   from b group by 1)
        select case when k=0 then '0' when k=1 then '1' when k=2 then '2' when k<=5 then '3-5'
                    when k<=9 then '6-9' when k<=19 then '10-19' else '20+' end products_viewed,
               count(*) sessions, avg((n_purchase>0)::int) conv
        from ses join x using (session_id_hash) group by 1 order by min(k)""",
    "G04b remove events: repeats over all events, SKU overlap": """
        with x as (select product_action a, lag(product_action) over (partition by session_id_hash
                                                    order by server_timestamp_epoch_ms) prev from b)
        select (select avg((prev='remove')::int) from x where a='remove') removes_after_remove_all_events,
               (select count(distinct product_sku_hash) from b where product_action='remove') remove_skus,
               (select count(distinct product_sku_hash) from b where product_action='remove' and product_sku_hash in
                   (select product_sku_hash from b where product_action in ('detail','add'))) also_viewed_or_added""",
    "G05b / G17b unpriced purchase SKUs": """
        select b.product_sku_hash, count(*) purchase_events,
               (select count(*) from b b2 where b2.product_sku_hash=b.product_sku_hash
                and b2.product_action in ('detail','add')) views_or_adds
        from b join c using (product_sku_hash)
        where product_action='purchase' and price_bucket is null group by 1 order by 2 desc limit 3""",
    "G07 daily sessions and adds, early February": """
        select (to_timestamp(server_timestamp_epoch_ms/1000) at time zone 'UTC')::date d, count(distinct session_id_hash) sessions,
               count(*) filter (product_action='add') adds
        from b where d between '2019-02-01' and '2019-02-09' group by 1 order by 1""",
    "G07b daily searches, early February": """
        select (to_timestamp(server_timestamp_epoch_ms/1000) at time zone 'UTC')::date d, count(*) searches
        from s where d between '2019-02-01' and '2019-02-09' group by 1 order by 1""",
    "G08b click-through before / after the Jan 29 logging change": """
        select (to_timestamp(server_timestamp_epoch_ms/1000) at time zone 'UTC')::date >= '2019-01-29' after_jan29, count(*) searches,
               avg((clicked_skus_hash is not null)::int) click_rate,
               avg((clicked_skus_hash is not null)::int) filter (product_skus_hash is not null) click_rate_with_list
        from s group by 1 order by 1""",
    "G09b conversion: no search / search without click / search with click": """
        with k as (select session_id_hash, max((clicked_skus_hash is not null)::int) clicked from s group by 1)
        select case when k.session_id_hash is null then 'no search' when clicked=1 then 'search, clicked'
                    else 'search, no click' end grp, count(*) sessions, avg((n_purchase>0)::int) conv
        from ses left join k using (session_id_hash) group by 1 order by 3""",
    "G10c search ratio standardised by event / products-viewed buckets": """
        with x as (select session_id_hash, count(distinct product_sku_hash) filter (product_action='detail') k
                   from b group by 1),
             y as (select (n_purchase>0)::int bought, searched,
                          case when n_events<=5 then 1 when n_events<=10 then 2 when n_events<=30 then 3 else 4 end eb,
                          case when k=0 then 0 when k<=2 then 1 when k<=5 then 2 when k<=10 then 3 else 4 end kb
                   from ses join x using (session_id_hash))
        select 'events' control, sum(w*cs)/sum(w*cn) ratio from
               (select eb, count(*) w, avg(bought) filter (searched) cs, avg(bought) filter (not searched) cn from y group by 1)
        union all
        select 'products viewed', sum(w*cs)/sum(w*cn) from
               (select kb, count(*) w, avg(bought) filter (searched) cs, avg(bought) filter (not searched) cn from y group by 1)""",
    "G11b clicked position, counting every click": """
        with q as (select string_split(regexp_replace(product_skus_hash, '[\\[\\]'' ]', '', 'g'), ',') shown,
                          unnest(string_split(regexp_replace(clicked_skus_hash, '[\\[\\]'' ]', '', 'g'), ',')) clicked
                   from s where clicked_skus_hash is not null and product_skus_hash is not null)
        select list_position(shown, clicked) pos, count(*) clicks from q group by 1 order by 2 desc limit 3""",
    "G13b purchases per add by price bucket": """
        select price_bucket, count(*) filter (product_action='purchase') / count(*) filter (product_action='add') purchase_per_add
        from b join c using (product_sku_hash) where price_bucket is not null group by 1 order by 1""",
    "G16 popularity (top 10% of viewed SKUs) vs adds and purchases, within price groups": """
        with x as (select product_sku_hash, count(*) filter (product_action='detail') d,
                          count(*) filter (product_action='add') a, count(*) filter (product_action='purchase') p
                   from b where product_sku_hash is not null group by 1 having d>0),
             y as (select x.*, price_bucket pb, ntile(10) over (order by d desc) decile from x join c using (product_sku_hash))
        select decile=1 top10pct, sum(d) views, sum(a)/sum(d) add_per_view, sum(p)/sum(d) purchase_per_view,
               avg(pb) mean_price_bucket,
               sum(a) filter (pb>=8)/sum(d) filter (pb>=8) add_per_view_buckets_8_10,
               sum(a) filter (pb<=5)/sum(d) filter (pb<=5) add_per_view_buckets_1_5
        from y group by 1 order by 1""",
    # --- added for the scorer reference review (ai-review-*.md, "Reference" sections) ---
    "G06b Apr 11-14 vs Mar 14 - Apr 10 (complete days, not a partial week)": """
        with x as (select session_id_hash, (min(to_timestamp(server_timestamp_epoch_ms/1000)) at time zone 'UTC')::date d
                   from b group by 1)
        select d >= '2019-04-11' apr_11_14, count(*) sessions, avg((n_purchase>0)::int) conv, avg((n_add>0)::int) add_rate
        from ses join x using (session_id_hash) where d between '2019-03-14' and '2019-04-14' group by 1""",
    "G17c viewed products without a price": """
        select count(distinct product_sku_hash) viewed_skus, count(distinct product_sku_hash) filter (price_bucket is null) without_price
        from b join c using (product_sku_hash) where product_action='detail'""",
    "G02b view-to-add variants": """
        with x as (select session_id_hash, min(server_timestamp_epoch_ms) filter (product_action='detail') tv,
                          min(server_timestamp_epoch_ms) filter (product_action='add') ta from b group by 1)
        select count(*) filter (n_add>0) / count(*) filter (n_detail>0) add_sessions_over_view_sessions,
               count(*) filter (tv is not null and ta>=tv) / count(*) filter (n_detail>0) ordered_view_then_add
        from ses join x using (session_id_hash)""",
    "G13c per viewed session-product pair, later add / purchase": """
        with v as (select session_id_hash, product_sku_hash,
                          min(server_timestamp_epoch_ms) filter (product_action='detail') tv,
                          max(server_timestamp_epoch_ms) filter (product_action='add') ta,
                          max(server_timestamp_epoch_ms) filter (product_action='purchase') tp
                   from b where product_sku_hash is not null group by 1, 2)
        select price_bucket, avg(coalesce(ta>tv, false)::int) add_rate, avg(coalesce(tp>tv, false)::int) purchase_rate
        from v join c using (product_sku_hash) where tv is not null and price_bucket in (1, 10) group by 1 order by 1""",
}

if __name__ == "__main__":
    for title, sql in QUERIES.items():
        print(f"\n## {title}")
        print(con.sql(sql).df().round(4).to_string(index=False))
