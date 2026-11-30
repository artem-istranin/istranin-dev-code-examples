"""Build reproducible session, session-product and search tables from local data.
Run profile_data.py first, then this script. No network access or data/ writes.
"""
import ast
import json
from pathlib import Path
import duckdb
import pandas as pd
con=duckdb.connect('eda.duckdb')
con.execute('SET threads=4')
Path('tables').mkdir(exist_ok=True)
def table(name,sql):
    con.execute(f'CREATE OR REPLACE TABLE {name} AS {sql}')
def export(name,sql):
    df=con.sql(sql).df(); df.to_csv(f'tables/{name}.csv',index=False)
    print('\n'+name+'\n'+df.to_string(index=False),flush=True)
    return df

table('b', '''SELECT * EXCLUDE(server_timestamp_epoch_ms),CAST(server_timestamp_epoch_ms AS BIGINT) ts
    FROM (SELECT DISTINCT * FROM b_raw)''')
table('session_base', '''SELECT session_id_hash,min(ts) start_ts,max(ts) end_ts,count(*) n_events,
    count(*) FILTER(WHERE product_action='detail') detail_events,
    count(DISTINCT product_sku_hash) FILTER(WHERE product_action='detail') viewed_skus,
    min(ts) FILTER(WHERE product_action='detail') detail_ts,
    min(ts) FILTER(WHERE product_action='add') add_ts,
    min(ts) FILTER(WHERE product_action='purchase') purchase_ts,
    count(*) FILTER(WHERE product_action='purchase') purchase_events,
    count(*) FILTER(WHERE product_action='remove') remove_events
    FROM b GROUP BY session_id_hash''')
table('session_ordered_add', '''SELECT s.session_id_hash,min(b.ts) ordered_add_ts FROM session_base s
    JOIN b ON b.session_id_hash=s.session_id_hash AND b.product_action='add' AND b.ts>=s.detail_ts GROUP BY 1''')
table('session_ordered_purchase', '''SELECT a.session_id_hash,min(b.ts) ordered_purchase_ts FROM session_ordered_add a
    JOIN b ON b.session_id_hash=a.session_id_hash AND b.product_action='purchase' AND b.ts>=a.ordered_add_ts GROUP BY 1''')
table('sessions', '''SELECT s.*,a.ordered_add_ts,p.ordered_purchase_ts,
    strftime(to_timestamp(start_ts/1000),'%Y-%m-%d') AS day,
    strftime(to_timestamp(start_ts/1000),'%Y-%m') month_label
    FROM session_base s LEFT JOIN session_ordered_add a USING(session_id_hash)
    LEFT JOIN session_ordered_purchase p USING(session_id_hash)''')
table('pair_base', '''SELECT session_id_hash,product_sku_hash,
    min(ts) FILTER(WHERE product_action='detail') detail_ts,
    min(ts) FILTER(WHERE product_action='add') add_ts,
    min(ts) FILTER(WHERE product_action='purchase') purchase_ts,
    min(ts) FILTER(WHERE product_action='remove') remove_ts,
    count(*) FILTER(WHERE product_action='detail') detail_events
    FROM b WHERE product_sku_hash IS NOT NULL GROUP BY 1,2''')
table('pair_ordered_add', '''SELECT p.session_id_hash,p.product_sku_hash,min(b.ts) ordered_add_ts
    FROM pair_base p JOIN b ON p.session_id_hash=b.session_id_hash AND p.product_sku_hash=b.product_sku_hash
    AND b.product_action='add' AND b.ts>=p.detail_ts GROUP BY 1,2''')
table('pair_ordered_purchase', '''SELECT p.session_id_hash,p.product_sku_hash,min(b.ts) ordered_purchase_ts
    FROM pair_ordered_add p JOIN b ON p.session_id_hash=b.session_id_hash AND p.product_sku_hash=b.product_sku_hash
    AND b.product_action='purchase' AND b.ts>=p.ordered_add_ts GROUP BY 1,2''')
table('pair_view_purchase', '''SELECT p.session_id_hash,p.product_sku_hash,min(b.ts) viewed_purchase_ts
    FROM pair_base p JOIN b ON p.session_id_hash=b.session_id_hash AND p.product_sku_hash=b.product_sku_hash
    AND b.product_action='purchase' AND b.ts>=p.detail_ts GROUP BY 1,2''')
table('pairs', '''SELECT p.*,a.ordered_add_ts,o.ordered_purchase_ts,v.viewed_purchase_ts,
    c.price_bucket,c.category_hash,split_part(c.category_hash,'/',1) category_top,
    c.product_sku_hash IS NOT NULL in_catalog,s.month_label
    FROM pair_base p LEFT JOIN pair_ordered_add a USING(session_id_hash,product_sku_hash)
    LEFT JOIN pair_ordered_purchase o USING(session_id_hash,product_sku_hash)
    LEFT JOIN pair_view_purchase v USING(session_id_hash,product_sku_hash)
    LEFT JOIN catalog c USING(product_sku_hash) JOIN sessions s USING(session_id_hash)''')

# Parse Python-literal lists safely; blank means unrecorded, not demonstrated zero results.
search=con.sql('SELECT * FROM s_raw').df()
parse_errors=[]
def parse_list(value, field, i):
    if pd.isna(value) or not str(value).strip(): return []
    try:
        result=ast.literal_eval(value)
        if not isinstance(result,list) or not all(isinstance(s,str) for s in result): raise ValueError('not list of strings')
        return result
    except (ValueError,SyntaxError) as exc:
        parse_errors.append({'row':i,'field':field,'error':str(exc)})
        return []
records=[]; clicks=[]
for i,row in search.iterrows():
    result=parse_list(row.product_skus_hash,'results',i)
    click=parse_list(row.clicked_skus_hash,'clicks',i)
    records.append((i,row.session_id_hash,int(row.server_timestamp_epoch_ms),pd.notna(row.product_skus_hash),
                    pd.notna(row.clicked_skus_hash),len(result),len(set(result)),len(click),len(set(click)),
                    len(set(click)-set(result)), len(set(click)&set(result))))
    for sku in set(click):
        clicks.append((i,row.session_id_hash,int(row.server_timestamp_epoch_ms),sku,
                       result.index(sku)+1 if sku in result else None))
parsed=pd.DataFrame(records,columns=['query_id','session_id_hash','ts','results_recorded','clicks_recorded',
    'n_results','n_unique_results','n_clicks','n_unique_clicks','n_unlisted_clicks','n_listed_clicks'])
click_df=pd.DataFrame(clicks,columns=['query_id','session_id_hash','ts','product_sku_hash','rank'])
con.register('parsed',parsed); table('search','SELECT * FROM parsed')
con.register('click_df',click_df); table('clicks','SELECT * FROM click_df')
Path('tables/search_parse_errors.json').write_text(json.dumps(parse_errors,indent=2))
table('search_sessions', '''SELECT session_id_hash,count(*) n_queries,min(ts) search_ts,max(ts) last_search_ts,
    sum(n_results) n_results,sum(n_clicks) n_clicks, count(*) FILTER(WHERE results_recorded) recorded_queries
    FROM search GROUP BY 1''')
table('sessions_search', '''SELECT s.*,coalesce(q.n_queries,0) n_queries,q.search_ts,q.last_search_ts,
    coalesce(q.n_clicks,0) n_clicks,coalesce(q.n_results,0) n_results,q.recorded_queries,
    CASE WHEN q.n_queries IS NULL THEN 'No recorded search' WHEN q.n_clicks>0 THEN 'Search: recorded click'
      ELSE 'Search: no recorded click' END search_group
    FROM sessions s LEFT JOIN search_sessions q USING(session_id_hash)''')
table('products', '''SELECT product_sku_hash,price_bucket,category_top,
    count(*) FILTER(WHERE detail_ts IS NOT NULL) view_sessions,
    count(*) FILTER(WHERE ordered_add_ts IS NOT NULL) add_sessions,
    count(*) FILTER(WHERE viewed_purchase_ts IS NOT NULL) buy_sessions,
    count(*) FILTER(WHERE ordered_purchase_ts IS NOT NULL) full_funnel_sessions,
    sum(detail_events) detail_events
    FROM pairs GROUP BY 1,2,3''')
export('funnel', '''SELECT count(*) sessions,count(detail_ts) detail_sessions,count(add_ts) any_add_sessions,
    count(purchase_ts) any_purchase_sessions,count(ordered_add_ts) ordered_add_sessions,
    count(ordered_purchase_ts) ordered_purchase_sessions,
    count(*) FILTER(WHERE purchase_ts IS NOT NULL AND add_ts IS NULL) buyers_no_add,
    count(*) FILTER(WHERE purchase_ts IS NOT NULL AND detail_ts IS NULL) buyers_no_detail,
    count(*) FILTER(WHERE add_ts IS NOT NULL AND detail_ts IS NULL) adders_no_detail,
    count(*) FILTER(WHERE ordered_add_ts=detail_ts) add_ties,
    count(*) FILTER(WHERE ordered_purchase_ts=ordered_add_ts) purchase_ties,
    count(*) FILTER(WHERE remove_events>0) remove_sessions,
    count(*) FILTER(WHERE end_ts-start_ts>1800000) over_30min,
    min(day) first_day,max(day) last_day FROM sessions''')
export('pair_funnel', '''SELECT count(*) pairs,count(detail_ts) viewed_pairs,count(add_ts) any_added_pairs,
    count(purchase_ts) any_bought_pairs,count(ordered_add_ts) ordered_add_pairs,
    count(viewed_purchase_ts) viewed_buy_pairs,count(ordered_purchase_ts) ordered_purchase_pairs,
    count(*) FILTER(WHERE purchase_ts IS NOT NULL AND add_ts IS NULL) buys_no_add,
    count(*) FILTER(WHERE purchase_ts IS NOT NULL AND detail_ts IS NULL) buys_no_detail FROM pairs''')
export('monthly', '''SELECT month_label,count(*) sessions,count(detail_ts) viewers,count(add_ts) adders,
    count(purchase_ts) buyers,count(*) FILTER(WHERE n_queries>0) searchers,
    count(*) FILTER(WHERE n_queries>0 AND purchase_ts IS NOT NULL) search_buyers FROM sessions_search GROUP BY 1 ORDER BY 1''')
export('daily', '''SELECT day,count(*) sessions,count(detail_ts) viewers,count(add_ts) adders,count(purchase_ts) buyers,
    count(*) FILTER(WHERE n_queries>0) searchers FROM sessions_search GROUP BY 1 ORDER BY 1''')
export('search_quality', '''SELECT count(*) queries,count(DISTINCT session_id_hash) sessions,
    count(*) FILTER(WHERE results_recorded) recorded_results,
    count(*) FILTER(WHERE n_clicks>0) clicked_queries,
    count(*) FILTER(WHERE NOT results_recorded AND n_clicks>0) clicked_blank_results,
    count(*) FILTER(WHERE n_unlisted_clicks>0) unlisted_click_queries,
    count(*) FILTER(WHERE n_results>n_unique_results) duplicate_result_queries,
    sum(n_clicks) clicks,sum(n_results) impressions,sum(n_unique_clicks) distinct_query_clicks,
    sum(n_unlisted_clicks) unlisted_clicks FROM search''')
export('search_coverage', '''SELECT count(*) queries,
    count(*) FILTER(WHERE s.session_id_hash IS NULL) unmatched_queries,
    count(*) FILTER(WHERE q.ts<s.start_ts) before_browsing_queries,
    count(*) FILTER(WHERE q.ts>s.end_ts) after_browsing_queries,
    count(DISTINCT q.session_id_hash) FILTER(WHERE s.session_id_hash IS NULL) unmatched_sessions
    FROM search q LEFT JOIN sessions s USING(session_id_hash)''')
export('search_groups', '''SELECT search_group,count(*) sessions,count(purchase_ts) buyers,
    count(add_ts) adders,median(n_events) median_events,median(viewed_skus) median_viewed_skus,
    count(*) FILTER(WHERE purchase_ts>=search_ts) buyers_first_purchase_after_search,
    count(*) FILTER(WHERE purchase_ts<search_ts) buyers_first_purchase_before_search
    FROM sessions_search GROUP BY 1 ORDER BY 1''')
export('search_activity', '''SELECT CASE WHEN viewed_skus=0 THEN '0' WHEN viewed_skus=1 THEN '1'
    WHEN viewed_skus BETWEEN 2 AND 3 THEN '2–3' WHEN viewed_skus BETWEEN 4 AND 9 THEN '4–9' ELSE '10+' END view_band,
    n_queries>0 searched,count(*) sessions,count(purchase_ts) buyers
    FROM sessions_search GROUP BY 1,2 ORDER BY 1,2''')
export('query_results', '''SELECT CASE WHEN NOT results_recorded THEN 'Blank / unrecorded' WHEN n_results=0 THEN 'Explicit empty'
    WHEN n_results<=5 THEN '1–5' WHEN n_results<=10 THEN '6–10' WHEN n_results<=20 THEN '11–20' ELSE '21+' END result_band,
    count(*) queries,count(*) FILTER(WHERE n_clicks>0) clicked_queries FROM search GROUP BY 1 ORDER BY 1''')
export('query_frequency', '''SELECT CASE WHEN n_queries=1 THEN '1' WHEN n_queries=2 THEN '2' WHEN n_queries<=4 THEN '3–4' ELSE '5+' END query_band,
    count(*) sessions,count(purchase_ts) buyers,count(*) FILTER(WHERE n_clicks>0) clicked_sessions FROM sessions_search WHERE n_queries>0 GROUP BY 1 ORDER BY 1''')
export('click_ranks', '''SELECT CASE WHEN rank=1 THEN '1' WHEN rank<=3 THEN '2–3' WHEN rank<=5 THEN '4–5'
    WHEN rank<=10 THEN '6–10' WHEN rank>10 THEN '11+' ELSE 'Not listed' END rank_band,count(*) clicks FROM clicks GROUP BY 1 ORDER BY 1''')
export('prices', '''SELECT price_bucket,count(*) view_pairs,count(DISTINCT product_sku_hash) viewed_skus,
    count(ordered_add_ts) adds,count(viewed_purchase_ts) buys,count(ordered_purchase_ts) full_funnel_buys
    FROM pairs WHERE detail_ts IS NOT NULL GROUP BY 1 ORDER BY 1''')
export('catalog_quality', '''SELECT count(*) catalog_skus,count(*) FILTER(WHERE price_bucket IS NULL) missing_price,
    (SELECT count(*) FROM products WHERE view_sessions>0) viewed_skus,
    (SELECT count(*) FROM pairs WHERE detail_ts IS NOT NULL AND NOT in_catalog) unmatched_view_pairs,
    (SELECT count(*) FROM pairs WHERE detail_ts IS NOT NULL AND price_bucket IS NULL) missing_price_view_pairs FROM catalog''')
export('categories', '''SELECT category_top,count(DISTINCT product_sku_hash) skus,count(*) view_pairs,
    count(ordered_add_ts) adds,count(viewed_purchase_ts) buys,avg(price_bucket) avg_bucket
    FROM pairs WHERE detail_ts IS NOT NULL GROUP BY 1 ORDER BY view_pairs DESC''')
export('price_by_category', '''SELECT category_top,price_bucket,count(*) view_pairs,count(ordered_add_ts) adds,
    count(viewed_purchase_ts) buys FROM pairs WHERE detail_ts IS NOT NULL AND price_bucket IS NOT NULL
    AND category_top IS NOT NULL GROUP BY 1,2''')
export('price_by_month', '''SELECT month_label,price_bucket,count(*) view_pairs,count(ordered_add_ts) adds,
    count(viewed_purchase_ts) buys FROM pairs WHERE detail_ts IS NOT NULL GROUP BY 1,2 ORDER BY 1,2''')
export('remove_repetition', '''SELECT count(*) remove_events,count(DISTINCT (session_id_hash,product_sku_hash)) remove_pairs,
    count(DISTINCT session_id_hash) remove_sessions FROM b WHERE product_action='remove' ''')
export('session_gaps', '''SELECT count(DISTINCT session_id_hash) sessions_with_gap_over_30min,max(gap)/60000 max_gap_minutes
    FROM (SELECT session_id_hash, ts-lag(ts) OVER(PARTITION BY session_id_hash ORDER BY ts) gap FROM b)
    WHERE gap>1800000''')
con.close()
