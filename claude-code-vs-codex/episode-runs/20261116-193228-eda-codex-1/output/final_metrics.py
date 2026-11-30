"""Additional report metrics and independent data-invariant checks."""
import json
import duckdb
from pathlib import Path
con=duckdb.connect('eda.duckdb')
def export(name,sql):
    df=con.sql(sql).df();df.to_csv(f'tables/{name}.csv',index=False);print(name);print(df.to_string(index=False))
export('search_periods', '''SELECT CASE WHEN ts<epoch_ms(TIMESTAMP '2019-01-29') THEN 'Jan 15–28' ELSE 'Jan 29–Apr 15' END period,
    count(*) queries,count(*) FILTER(WHERE n_clicks>0) clicked_queries,
    count(*) FILTER(WHERE results_recorded) recorded_queries,
    count(*) FILTER(WHERE n_clicks>0 AND results_recorded) clicked_recorded_queries
    FROM search GROUP BY 1 ORDER BY 1''')
export('search_buyer_periods', '''SELECT CASE WHEN day<'2019-01-29' THEN 'Jan 15–28' ELSE 'Jan 29–Apr 15' END period,
    n_queries>0 searched,count(*) sessions,count(purchase_ts) buyers FROM sessions_search GROUP BY 1,2 ORDER BY 1,2''')
export('search_summary', '''SELECT (SELECT count(*) FROM search) queries,
    (SELECT count(*) FROM search_sessions) search_sessions,
    (SELECT count(*) FROM sessions_search WHERE n_queries>0) matched_search_sessions,
    (SELECT sum(n_queries) FROM search_sessions) total_queries,
    (SELECT count(*) FROM search_sessions WHERE n_queries=1) one_query_sessions,
    (SELECT median(n_queries) FROM search_sessions) median_queries,
    (SELECT count(*) FROM search_sessions WHERE n_clicks>0) clicked_search_sessions,
    (SELECT count(*) FROM search_sessions WHERE n_queries>=5) five_plus_query_sessions''')
export('funnel_sensitivity', '''SELECT count(*) sessions,count(detail_ts) viewers,
    count(*) FILTER(WHERE EXISTS(SELECT 1 FROM b WHERE b.session_id_hash=s.session_id_hash AND product_action='purchase' AND b.ts>s.add_ts)) add_then_buyers,
    count(*) FILTER(WHERE n_events=1) one_event_sessions,
    count(*) FILTER(WHERE detail_ts IS NULL) no_detail_sessions
    FROM sessions s''')
export('price_sensitivity', '''SELECT CASE WHEN s.day IN ('2019-01-15','2019-04-15') OR s.day BETWEEN '2019-02-03' AND '2019-02-07'
    THEN 'Suspect / partial dates' ELSE 'Other dates' END period,p.price_bucket,
    count(*) view_pairs,count(p.ordered_add_ts) adds,count(p.viewed_purchase_ts) buys
    FROM pairs p JOIN sessions s USING(session_id_hash) WHERE p.detail_ts IS NOT NULL GROUP BY 1,2''')
# Distinct raw-event counts do not change unique-session outcomes.
assert con.sql('SELECT count(*) FROM b').fetchall()[0][0]==3598694-138
assert con.sql("SELECT count(DISTINCT session_id_hash) FROM b_raw WHERE product_action='purchase'").fetchall()[0][0]==con.sql('SELECT count(*) FROM sessions WHERE purchase_ts IS NOT NULL').fetchall()[0][0]
assert con.sql('SELECT count(*) FROM pairs WHERE ordered_purchase_ts IS NOT NULL AND (ordered_add_ts IS NULL OR detail_ts IS NULL OR ordered_purchase_ts<ordered_add_ts OR ordered_add_ts<detail_ts)').fetchall()[0][0]==0
assert con.sql('SELECT count(*) FROM pairs WHERE viewed_purchase_ts<detail_ts').fetchall()[0][0]==0
assert con.sql('SELECT count(*)-count(DISTINCT product_sku_hash) FROM catalog').fetchall()[0][0]==0
assert len(json.loads(Path('tables/search_parse_errors.json').read_text()))==0
assert con.sql('SELECT count(*) FROM search WHERE n_unique_clicks>n_clicks OR n_unique_results>n_results').fetchall()[0][0]==0
assert con.sql('SELECT count(*) FROM holdout_pairs p JOIN sessions s USING(session_id_hash) WHERE s.day<\'2019-03-16\' OR s.day>=\'2019-04-15\'').fetchall()[0][0]==0
Path('tables/validation.txt').write_text('Passed: exact deduplication count; raw vs deduplicated buyer-session count; chronological nested product funnel; view-before-purchase; unique catalog join key; all search lists parsed; list count consistency; holdout dates.\n')
con.close()
