"""Quality sensitivity, search timing, and out-of-time product popularity."""
from pathlib import Path
import duckdb
import pandas as pd
import numpy as np
con=duckdb.connect('eda.duckdb')
con.execute('SET threads=4')
def export(name,sql):
    df=con.sql(sql).df(); df.to_csv(f'tables/{name}.csv',index=False)
    print('\n'+name+'\n'+df.to_string(index=False),flush=True); return df
export('bounds', '''SELECT to_timestamp(min(ts)/1000) first_event,to_timestamp(max(ts)/1000) last_event FROM b''')
export('action_quality', '''SELECT product_action,count(*) events,count(DISTINCT b.product_sku_hash) skus,
    count(*) FILTER(WHERE c.price_bucket IS NULL) missing_price_events,
    count(DISTINCT b.product_sku_hash) FILTER(WHERE c.price_bucket IS NULL) missing_price_skus
    FROM b LEFT JOIN catalog c USING(product_sku_hash) WHERE product_action IS NOT NULL GROUP BY 1''')
export('buyer_paths', '''SELECT CASE WHEN ordered_purchase_ts IS NOT NULL THEN 'Ordered view → add → purchase'
    WHEN detail_ts IS NULL AND add_ts IS NULL THEN 'No recorded view or add'
    WHEN detail_ts IS NULL THEN 'No recorded view'
    WHEN add_ts IS NULL THEN 'No recorded add'
    ELSE 'All stages; no observed ordered path' END pathway,count(*) buyers
    FROM sessions WHERE purchase_ts IS NOT NULL GROUP BY 1 ORDER BY buyers DESC''')
export('search_daily', '''SELECT strftime(to_timestamp(ts/1000),'%Y-%m-%d') AS day,count(*) queries,
    count(*) FILTER(WHERE results_recorded) recorded_results,count(*) FILTER(WHERE n_clicks>0) clicked_queries
    FROM search GROUP BY 1 ORDER BY 1''')
export('search_matched_quality', '''SELECT s.session_id_hash IS NOT NULL matched,count(*) queries,
    count(DISTINCT q.session_id_hash) sessions,count(*) FILTER(WHERE results_recorded) results_recorded,
    count(*) FILTER(WHERE n_clicks>0) clicked_queries
    FROM search q LEFT JOIN sessions s USING(session_id_hash) GROUP BY 1''')
export('search_timing', '''SELECT count(*) search_sessions,count(*) FILTER(WHERE s.purchase_ts IS NOT NULL) buyers,
    count(*) FILTER(WHERE s.purchase_ts<q.search_ts) first_purchase_before_search,
    count(*) FILTER(WHERE s.purchase_ts=q.search_ts) first_purchase_at_search,
    count(*) FILTER(WHERE s.purchase_ts>q.search_ts) first_purchase_after_search,
    count(*) FILTER(WHERE exists(SELECT 1 FROM b WHERE b.session_id_hash=s.session_id_hash AND product_action='purchase' AND ts>q.search_ts)) any_purchase_after_search
    FROM sessions s JOIN search_sessions q USING(session_id_hash)''')
export('sensitivity', '''SELECT CASE WHEN day IN ('2019-01-15','2019-04-15') OR day BETWEEN '2019-02-03' AND '2019-02-07'
    THEN 'Suspect / partial dates' ELSE 'Other dates' END period,
    count(*) sessions,count(detail_ts) viewers,count(ordered_add_ts) ordered_adders,count(ordered_purchase_ts) ordered_buyers,
    count(purchase_ts) buyers,count(*) FILTER(WHERE n_queries>0) searchers,
    count(*) FILTER(WHERE n_queries>0 AND purchase_ts IS NOT NULL) search_buyers,
    count(*) FILTER(WHERE n_queries=0) nonsearchers,count(*) FILTER(WHERE n_queries=0 AND purchase_ts IS NOT NULL) nonsearch_buyers
    FROM sessions_search GROUP BY 1''')
export('strict_funnel', '''WITH a AS (SELECT s.session_id_hash,min(b.ts) ts FROM sessions s JOIN b
    ON s.session_id_hash=b.session_id_hash AND b.product_action='add' AND b.ts>s.detail_ts GROUP BY 1),
    p AS (SELECT a.session_id_hash,min(b.ts) ts FROM a JOIN b ON a.session_id_hash=b.session_id_hash
    AND b.product_action='purchase' AND b.ts>a.ts GROUP BY 1)
    SELECT (SELECT count(*) FROM a) strict_adds,(SELECT count(*) FROM p) strict_purchases''')
export('same_product_session_funnel', '''SELECT count(DISTINCT session_id_hash) FILTER(WHERE ordered_add_ts IS NOT NULL) add_sessions,
    count(DISTINCT session_id_hash) FILTER(WHERE ordered_purchase_ts IS NOT NULL) purchase_sessions
    FROM pairs''')
export('time_to_purchase', '''SELECT median((ordered_purchase_ts-detail_ts)/60000) median_minutes,
    quantile_cont((ordered_purchase_ts-detail_ts)/60000,.25) p25_minutes,
    quantile_cont((ordered_purchase_ts-detail_ts)/60000,.75) p75_minutes
    FROM sessions WHERE ordered_purchase_ts IS NOT NULL''')

# Use whole-session allocation by start date so a session cannot leak across periods.
# First 60 calendar dates (Jan 15–Mar 15), next 30 full dates (Mar 16–Apr 14).
con.execute('''CREATE OR REPLACE TABLE historical_products AS
    SELECT p.product_sku_hash,count(*) view_sessions FROM pairs p JOIN sessions s USING(session_id_hash)
    WHERE p.detail_ts IS NOT NULL AND s.day<'2019-03-16' GROUP BY 1''')
con.execute('''CREATE OR REPLACE TABLE historical_ranks AS SELECT *,
    rank() OVER(ORDER BY view_sessions DESC) popularity_rank,count(*) OVER() total_skus
    FROM historical_products''')
con.execute('''CREATE OR REPLACE TABLE holdout_pairs AS
    SELECT p.*,r.view_sessions historical_views,r.popularity_rank,r.total_skus,
    CASE WHEN r.product_sku_hash IS NULL THEN 'No earlier views'
    WHEN r.popularity_rank<=ceil(r.total_skus*.01) THEN 'Top 1%'
    WHEN r.popularity_rank<=ceil(r.total_skus*.10) THEN 'Next 9%'
    ELSE 'Remaining 90%' END popularity_group
    FROM pairs p JOIN sessions s USING(session_id_hash) LEFT JOIN historical_ranks r USING(product_sku_hash)
    WHERE p.detail_ts IS NOT NULL AND s.day>='2019-03-16' AND s.day<'2019-04-15' ''')
export('historical_popularity', '''SELECT CASE WHEN popularity_rank<=ceil(total_skus*.01) THEN 'Top 1%'
    WHEN popularity_rank<=ceil(total_skus*.10) THEN 'Next 9%' ELSE 'Remaining 90%' END popularity_group,
    count(*) skus,min(view_sessions) min_history_views,max(view_sessions) max_history_views,sum(view_sessions) historical_view_pairs
    FROM historical_ranks GROUP BY 1''')
export('popularity_holdout', '''SELECT popularity_group,count(DISTINCT product_sku_hash) evaluated_skus,
    count(*) view_pairs,count(ordered_add_ts) adds,count(viewed_purchase_ts) buys,
    avg(price_bucket) mean_price_bucket FROM holdout_pairs GROUP BY 1''')
export('popularity_price', '''SELECT popularity_group,price_bucket,count(*) view_pairs,count(ordered_add_ts) adds,
    count(viewed_purchase_ts) buys FROM holdout_pairs WHERE price_bucket IS NOT NULL GROUP BY 1,2''')
export('popularity_category', '''SELECT popularity_group,category_top,count(*) view_pairs,count(ordered_add_ts) adds,
    count(viewed_purchase_ts) buys FROM holdout_pairs GROUP BY 1,2''')
export('product_concentration', '''WITH p AS (SELECT *,row_number() OVER(ORDER BY view_sessions DESC, product_sku_hash) r,
    count(*) OVER() n FROM products WHERE view_sessions>0)
    SELECT CASE WHEN r<=ceil(n*.01) THEN 'Top 1%' WHEN r<=ceil(n*.10) THEN 'Next 9%' ELSE 'Remaining 90%' END popularity_group,
    count(*) skus,sum(view_sessions) views,sum(add_sessions) adds,sum(buy_sessions) buys,
    count(*) FILTER(WHERE buy_sessions=0) no_purchase_skus FROM p GROUP BY 1''')

# Direct standardization within the three largest hashed top-level categories.
pc=pd.read_csv('tables/price_by_category.csv'); cats=pd.read_csv('tables/categories.csv').head(3)
pc=pc[pc.category_top.isin(cats.category_top)].copy()
weights=pc.groupby('category_top').view_pairs.sum()
weights=weights/weights.sum()
rows=[]
for price,g in pc.groupby('price_bucket'):
    rows.append({'price_bucket':price,'std_add_rate':sum(g.set_index('category_top').adds/g.set_index('category_top').view_pairs*weights),
                 'std_buy_rate':sum(g.set_index('category_top').buys/g.set_index('category_top').view_pairs*weights),
                 'min_category_n':g.view_pairs.min()})
pd.DataFrame(rows).to_csv('tables/price_standardized.csv',index=False)
print('\nprice_standardized\n'+pd.DataFrame(rows).to_string(index=False))

# Standardize popular groups to a common held-out price mix; exclude no-history group.
pp=pd.read_csv('tables/popularity_price.csv')
pp=pp[pp.popularity_group!='No earlier views']
common=pp.groupby('price_bucket').popularity_group.nunique()
common=common[common==pp.popularity_group.nunique()].index
pp=pp[pp.price_bucket.isin(common)]
w=pp.groupby('price_bucket').view_pairs.sum(); w=w/w.sum()
rows=[]
for group,g in pp.groupby('popularity_group'):
    rates=g.set_index('price_bucket')
    rows.append({'popularity_group':group,'std_add_rate':sum(rates.adds/rates.view_pairs*w),
                 'std_buy_rate':sum(rates.buys/rates.view_pairs*w),'min_price_n':g.view_pairs.min(),'included_view_pairs':g.view_pairs.sum(),'min_price_bucket':int(min(common)),'max_price_bucket':int(max(common))})
pd.DataFrame(rows).to_csv('tables/popularity_standardized.csv',index=False)
print('\npopularity_standardized\n'+pd.DataFrame(rows).to_string(index=False))
con.close()
