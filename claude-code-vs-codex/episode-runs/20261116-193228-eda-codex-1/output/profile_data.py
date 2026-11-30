"""Initial data audit. Run: python profile_data.py (creates eda.duckdb)."""
import duckdb
con = duckdb.connect('eda.duckdb')
con.execute("SET threads=4")
for name, sql in {
'b_raw': "SELECT * FROM read_csv('data/browsing_train.csv', header=true, all_varchar=true)",
's_raw': "SELECT session_id_hash,server_timestamp_epoch_ms,clicked_skus_hash,product_skus_hash FROM read_csv('data/search_train.csv', header=true, all_varchar=true)",
'catalog': "SELECT product_sku_hash,category_hash,TRY_CAST(price_bucket AS INTEGER) price_bucket FROM read_csv('data/sku_to_content.csv', header=true, all_varchar=true)",
}.items():
    con.execute(f'CREATE OR REPLACE TABLE {name} AS {sql}')
def q(title,sql):
    print('\n'+title, flush=True)
    print(con.sql(sql).df().to_string(index=False), flush=True)
q('BASIC BROWSING', '''SELECT count(*) rows, count(distinct session_id_hash) sessions, count(distinct product_sku_hash) skus,
    min(try_cast(server_timestamp_epoch_ms as bigint)) min_ts, max(try_cast(server_timestamp_epoch_ms as bigint)) max_ts,
    count(*) filter(where session_id_hash is null) missing_session,
    count(*) filter(where try_cast(server_timestamp_epoch_ms as bigint) is null) bad_ts FROM b_raw''')
q('ACTIONS', '''SELECT event_type,product_action,count(*) rows, count(distinct session_id_hash) sessions,
    count(*) filter(where product_sku_hash is null) missing_sku FROM b_raw GROUP BY ALL ORDER BY rows DESC''')
q('DUPLICATES', '''SELECT (SELECT count(*) FROM b_raw) - (SELECT count(*) FROM (SELECT DISTINCT * FROM b_raw)) browsing_exact,
    (SELECT count(*) FROM s_raw) - (SELECT count(*) FROM (SELECT DISTINCT * FROM s_raw)) search_without_vector_exact''')
q('SEARCH', '''SELECT count(*) rows, count(distinct session_id_hash) sessions,
 min(try_cast(server_timestamp_epoch_ms as bigint)) min_ts,max(try_cast(server_timestamp_epoch_ms as bigint)) max_ts,
 count(*) filter(where product_skus_hash is null) null_results,
 count(*) filter(where clicked_skus_hash is null) null_clicks,
 count(*) filter(where product_skus_hash='[]') empty_results,
 count(*) filter(where clicked_skus_hash='[]') empty_clicks,
 count(*) filter(where session_id_hash is null) null_sessions FROM s_raw''')
q('CATALOG', '''SELECT count(*) rows,count(distinct product_sku_hash) skus,
    count(*) filter(where category_hash is null) null_category,
    count(*) filter(where price_bucket is null) null_price FROM catalog''')
q('PRICES', 'SELECT price_bucket,count(*) skus FROM catalog GROUP BY ALL ORDER BY 1')
q('BROWSING DAYS', '''SELECT strftime(to_timestamp(try_cast(server_timestamp_epoch_ms as bigint)/1000),'%Y-%m') AS month_label,
    count(*) events,count(distinct session_id_hash) sessions FROM b_raw GROUP BY ALL ORDER BY 1''')
q('SEARCH COVERAGE', '''SELECT count(distinct s.session_id_hash) search_sessions,
    count(distinct s.session_id_hash) filter(where b.session_id_hash is null) search_only_sessions
    FROM s_raw s LEFT JOIN (SELECT DISTINCT session_id_hash FROM b_raw) b USING(session_id_hash)''')
q('CATALOG COVERAGE', '''SELECT product_action,count(*) events,count(*) filter(where c.product_sku_hash is null) unmatched_events,
    count(*) filter(where price_bucket is null) missing_price_events FROM b_raw b LEFT JOIN catalog c USING(product_sku_hash)
    WHERE product_action is not null GROUP BY ALL''')
con.close()
