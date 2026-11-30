"""Reproduce the EDA offline: python analyze.py

Reads data/ without modifying it. Writes tables/, plots/, report.md and a DuckDB
temporary working database (removed on completion).
Python packages: pandas, numpy, duckdb, matplotlib.
Counts are descriptive, not estimates of causal effects or unique shoppers.
"""
from pathlib import Path
import ast
import json
import tempfile
import sys
import platform
import hashlib
import matplotlib
import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'tables'
OUT.mkdir(exist_ok=True)
working_dir = tempfile.TemporaryDirectory(prefix='.eda_work_', dir=ROOT)
c = duckdb.connect(str(Path(working_dir.name) / 'working.duckdb'))
c.execute('SET threads=4')
c.execute("SET TimeZone='UTC'")

def table(name, sql):
    df = c.execute(sql).fetchdf()
    df.to_csv(OUT / f'{name}.csv', index=False)
    return df

def scalar(sql):
    return c.execute(sql).fetchone()[0]

print('Loading source files', flush=True)
for name, file in [('browse_raw','browsing_train.csv'),('search_raw','search_train.csv'),('catalog_raw','sku_to_content.csv')]:
    path = str(ROOT / 'data' / file).replace("'", "''")
    c.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM read_csv_auto('{path}')")
c.execute('CREATE OR REPLACE TABLE b AS SELECT DISTINCT * FROM browse_raw')
c.execute('CREATE OR REPLACE TABLE s AS SELECT DISTINCT * FROM search_raw')
assert scalar('SELECT count(*)-count(distinct product_sku_hash) FROM catalog_raw') == 0
assert scalar('SELECT count(*) FROM b WHERE session_id_hash IS NULL OR server_timestamp_epoch_ms IS NULL') == 0
assert scalar('SELECT count(*) FROM s WHERE session_id_hash IS NULL OR server_timestamp_epoch_ms IS NULL') == 0
assert scalar("SELECT count(*) FROM b WHERE product_action IS NOT NULL AND product_action NOT IN ('detail','add','purchase','remove')") == 0
quality = dict(
    browsing_rows=scalar('SELECT count(*) FROM browse_raw'),
    browsing_duplicates=scalar('SELECT (SELECT count(*) FROM browse_raw)-count(*) FROM b'),
    search_rows=scalar('SELECT count(*) FROM search_raw'),
    search_duplicates=scalar('SELECT (SELECT count(*) FROM search_raw)-count(*) FROM s'),
    catalog_skus=scalar('SELECT count(*) FROM catalog_raw'),
    catalog_missing_price=scalar('SELECT count(*) FROM catalog_raw WHERE price_bucket IS NULL'),
    catalog_missing_category=scalar('SELECT count(*) FROM catalog_raw WHERE category_hash IS NULL'),
    unmatched_product_events=scalar('SELECT count(*) FROM b ANTI JOIN catalog_raw USING(product_sku_hash) WHERE product_action IS NOT NULL'),
    action_missing_sku=scalar('SELECT count(*) FROM b WHERE product_action IS NOT NULL AND product_sku_hash IS NULL'),
    start_ms=scalar('SELECT min(server_timestamp_epoch_ms) FROM b'),
    end_ms=scalar('SELECT max(server_timestamp_epoch_ms) FROM b'),
)
table('action_counts', '''SELECT event_type,product_action,count(*) events,count(distinct session_id_hash) sessions,count(distinct product_sku_hash) skus FROM b GROUP BY ALL''')
table('metadata_coverage', '''SELECT product_action,count(*) events,count(*) FILTER(WHERE price_bucket IS NULL) missing_price,count(*) FILTER(WHERE category_hash IS NULL) missing_category FROM b LEFT JOIN catalog_raw USING(product_sku_hash) WHERE product_action IS NOT NULL GROUP BY 1''')
quality['sessions_with_gap_over_30min'] = scalar('''SELECT count(distinct session_id_hash) FROM (SELECT session_id_hash,server_timestamp_epoch_ms-lag(server_timestamp_epoch_ms) OVER(PARTITION BY session_id_hash ORDER BY server_timestamp_epoch_ms) gap FROM b) WHERE gap>1800000''')

print('Reconstructing timestamp-ordered session and product funnels', flush=True)
c.execute('''CREATE OR REPLACE TABLE sessions AS SELECT session_id_hash,min(server_timestamp_epoch_ms) start_ts,max(server_timestamp_epoch_ms) end_ts,min(server_timestamp_epoch_ms) FILTER(WHERE product_action='detail') detail_ts,min(server_timestamp_epoch_ms) FILTER(WHERE product_action='add') add_ts,min(server_timestamp_epoch_ms) FILTER(WHERE product_action='purchase') buy_ts,count(*) events,count(*) FILTER(WHERE event_type='pageview') pageviews,count(distinct product_sku_hash) skus FROM b GROUP BY 1''')
# A valid path can follow an earlier out-of-order cart event: choose each next
# stage AFTER the prior eligible stage, not just each action's global minimum.
c.execute('''CREATE OR REPLACE TABLE session_paths AS WITH adds AS (
 SELECT s.*,min(b.server_timestamp_epoch_ms) FILTER(WHERE b.product_action='add' AND b.server_timestamp_epoch_ms>=s.detail_ts) path_add_ts
 FROM sessions s LEFT JOIN b USING(session_id_hash) GROUP BY ALL)
 SELECT a.*,min(b.server_timestamp_epoch_ms) FILTER(WHERE b.product_action='purchase' AND b.server_timestamp_epoch_ms>=a.path_add_ts) path_buy_ts
 FROM adds a LEFT JOIN b USING(session_id_hash) GROUP BY ALL''')
c.execute('''CREATE OR REPLACE TABLE pairs AS SELECT session_id_hash,product_sku_hash,min(server_timestamp_epoch_ms) FILTER(WHERE product_action='detail') detail_ts,min(server_timestamp_epoch_ms) FILTER(WHERE product_action='add') add_ts,min(server_timestamp_epoch_ms) FILTER(WHERE product_action='purchase') buy_ts FROM b WHERE product_action IS NOT NULL GROUP BY 1,2''')
c.execute('''CREATE OR REPLACE TABLE pair_paths AS WITH after_view AS (
 SELECT p.*,min(b.server_timestamp_epoch_ms) FILTER(WHERE b.product_action='add' AND b.server_timestamp_epoch_ms>=p.detail_ts) path_add_ts,min(b.server_timestamp_epoch_ms) FILTER(WHERE b.product_action='purchase' AND b.server_timestamp_epoch_ms>=p.detail_ts) view_buy_ts
 FROM pairs p LEFT JOIN b USING(session_id_hash,product_sku_hash) GROUP BY ALL)
 SELECT p.*,min(b.server_timestamp_epoch_ms) FILTER(WHERE b.product_action='purchase' AND b.server_timestamp_epoch_ms>=p.path_add_ts) path_buy_ts FROM after_view p LEFT JOIN b USING(session_id_hash,product_sku_hash) GROUP BY ALL''')
table('funnel', '''SELECT 'Sessions (any product)' unit,count(*) total,count(*) FILTER(WHERE detail_ts IS NOT NULL) viewed,count(*) FILTER(WHERE path_add_ts IS NOT NULL) added,count(*) FILTER(WHERE path_buy_ts IS NOT NULL) bought,count(*) FILTER(WHERE add_ts IS NOT NULL) any_add,count(*) FILTER(WHERE buy_ts IS NOT NULL) any_buy FROM session_paths UNION ALL SELECT 'Session-product pairs',count(*),count(*) FILTER(WHERE detail_ts IS NOT NULL),count(*) FILTER(WHERE path_add_ts IS NOT NULL),count(*) FILTER(WHERE path_buy_ts IS NOT NULL),count(*) FILTER(WHERE add_ts IS NOT NULL),count(*) FILTER(WHERE buy_ts IS NOT NULL) FROM pair_paths''')
table('purchase_path_quality', '''SELECT 'Sessions' unit,count(*) buyers,count(*) FILTER(WHERE add_ts IS NULL) no_add,count(*) FILTER(WHERE detail_ts IS NULL) no_detail,count(*) FILTER(WHERE path_buy_ts IS NULL) no_full_path,count(*) FILTER(WHERE path_buy_ts=path_add_ts OR path_add_ts=detail_ts) tied_path FROM session_paths WHERE buy_ts IS NOT NULL UNION ALL SELECT 'Session-product pairs',count(*),count(*) FILTER(WHERE add_ts IS NULL),count(*) FILTER(WHERE detail_ts IS NULL),count(*) FILTER(WHERE path_buy_ts IS NULL),count(*) FILTER(WHERE path_buy_ts=path_add_ts OR path_add_ts=detail_ts) FROM pair_paths WHERE buy_ts IS NOT NULL''')
# Strict timestamp sensitivity: equality does not establish within-timestamp order.
table('strict_funnel', '''WITH a AS (SELECT s.session_id_hash,min(b.server_timestamp_epoch_ms) t FROM sessions s JOIN b USING(session_id_hash) WHERE b.product_action='add' AND b.server_timestamp_epoch_ms>s.detail_ts GROUP BY 1), p AS (SELECT a.session_id_hash,min(b.server_timestamp_epoch_ms) t FROM a JOIN b USING(session_id_hash) WHERE b.product_action='purchase' AND b.server_timestamp_epoch_ms>a.t GROUP BY 1) SELECT (SELECT count(*) FROM a) adds,(SELECT count(*) FROM p) buys''')
table('weekly', '''SELECT date_trunc('week',to_timestamp(start_ts/1000)) week_start,count(*) sessions,count(*) FILTER(WHERE buy_ts IS NOT NULL) buyers FROM sessions GROUP BY 1 ORDER BY 1''')

print('Parsing search lists with ast.literal_eval', flush=True)
sdf = c.execute('SELECT * EXCLUDE(query_vector) FROM s').fetchdf()
def parse_list(value):
    if pd.isna(value):
        return None
    parsed = ast.literal_eval(value)
    if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
        raise ValueError('Unexpected search list schema')
    return parsed
results = sdf.product_skus_hash.map(parse_list)
clicks = sdf.clicked_skus_hash.map(parse_list)
sdf['results_present'] = results.notna()
sdf['clicks_present'] = clicks.notna()
sdf['result_count'] = results.map(lambda x: len(x) if x is not None else 0)
sdf['click_count'] = clicks.map(lambda x: len(x) if x is not None else 0)
sdf['unique_results'] = results.map(lambda x: len(set(x)) if x is not None else 0)
sdf['unique_clicks'] = clicks.map(lambda x: len(set(x)) if x is not None else 0)
sdf['has_click'] = sdf.click_count > 0
sdf['has_results'] = sdf.result_count > 0
sdf['clicks_outside_results'] = [len(set(k)-set(r)) if r is not None and k is not None else 0 for r,k in zip(results,clicks)]
sdf['has_outside_click'] = sdf.clicks_outside_results > 0
quality['result_list_explicit_empty'] = int(sum(x == [] for x in results if x is not None))
quality['click_list_explicit_empty'] = int(sum(x == [] for x in clicks if x is not None))
quality['search_duplicate_result_entries'] = int((sdf.result_count-sdf.unique_results).sum())
quality['search_duplicate_click_entries'] = int((sdf.click_count-sdf.unique_clicks).sum())
quality['queries_click_outside_results'] = int(sdf.has_outside_click.sum())
quality['click_entries'] = int(sdf.click_count.sum())
quality['unique_query_sku_clicks'] = int(sdf.unique_clicks.sum())
quality['queries_repeated_click_sku'] = int((sdf.click_count>sdf.unique_clicks).sum())
c.register('parsed_search_df', sdf.drop(columns=['product_skus_hash','clicked_skus_hash']))
c.execute('CREATE OR REPLACE TABLE queries AS SELECT * FROM parsed_search_df')
c.execute('''CREATE OR REPLACE TABLE search_sessions AS SELECT session_id_hash,count(*) queries,min(server_timestamp_epoch_ms) first_search,max(has_click) has_click,sum(click_count) clicks,max(has_results) has_results FROM queries GROUP BY 1''')
table('search_lists', '''SELECT results_present,clicks_present,has_results,has_click,count(*) queries,count(*) FILTER(WHERE has_outside_click) outside_click_queries FROM queries GROUP BY ALL ORDER BY results_present DESC,has_click DESC''')
table('query_intensity', '''SELECT CASE WHEN queries=1 THEN '1' WHEN queries=2 THEN '2' WHEN queries<=5 THEN '3–5' ELSE '6+' END query_group,count(*) sessions,sum(queries) queries FROM search_sessions GROUP BY 1''')
table('search_overlap', '''SELECT s.session_id_hash IS NOT NULL browsing_observed,count(*) search_sessions,sum(q.queries) queries FROM search_sessions q LEFT JOIN sessions s USING(session_id_hash) GROUP BY 1''')
table('search_association', '''SELECT CASE WHEN q.session_id_hash IS NULL THEN 'No recorded search' ELSE 'Recorded search' END cohort,count(*) sessions,count(*) FILTER(WHERE buy_ts IS NOT NULL) buyers,count(*) FILTER(WHERE buy_ts>=first_search) first_buy_after_search,count(*) FILTER(WHERE buy_ts<first_search) first_buy_before_search FROM sessions s LEFT JOIN search_sessions q USING(session_id_hash) GROUP BY 1''')
table('search_click_association', '''SELECT q.has_click,count(*) sessions,count(*) FILTER(WHERE s.buy_ts IS NOT NULL) buyers,count(*) FILTER(WHERE s.buy_ts>=q.first_search) first_buy_after_search FROM sessions s JOIN search_sessions q USING(session_id_hash) GROUP BY 1''')
table('search_weekly', '''SELECT date_trunc('week',to_timestamp(start_ts/1000)) week_start,q.session_id_hash IS NOT NULL searched,count(*) sessions,count(*) FILTER(WHERE buy_ts IS NOT NULL) buyers FROM sessions s LEFT JOIN search_sessions q USING(session_id_hash) GROUP BY 1,2 ORDER BY 1,2''')
quality['search_only_sessions'] = scalar('SELECT count(*) FROM search_sessions ANTI JOIN sessions USING(session_id_hash)')
quality['union_sessions'] = scalar('SELECT count(*) FROM (SELECT session_id_hash FROM sessions UNION SELECT session_id_hash FROM search_sessions)')
quality['queries_median_results_when_present'] = float(sdf.loc[sdf.results_present,'result_count'].median())

print('Calculating product, price and prospective popularity summaries', flush=True)
c.execute('''CREATE OR REPLACE TABLE viewed AS SELECT p.*,c.price_bucket,c.category_hash,s.start_ts FROM pair_paths p LEFT JOIN catalog_raw c USING(product_sku_hash) JOIN sessions s USING(session_id_hash) WHERE p.detail_ts IS NOT NULL''')
table('price', '''SELECT price_bucket,count(*) viewed_pairs,count(distinct product_sku_hash) skus,count(*) FILTER(WHERE path_add_ts IS NOT NULL) added_pairs,count(*) FILTER(WHERE view_buy_ts IS NOT NULL) bought_pairs,count(*) FILTER(WHERE path_buy_ts IS NOT NULL) full_path_pairs FROM viewed GROUP BY 1 ORDER BY 1''')
# Pool adjacent buckets for a readable category-mix sensitivity analysis.
# Use each category's common exposure weight in all price bands; retain only
# categories with >=100 viewed pairs in EACH band, ensuring common support.
c.execute('''CREATE OR REPLACE TABLE price_categories AS SELECT category_hash,CASE WHEN price_bucket<=3 THEN '1–3' WHEN price_bucket<=7 THEN '4–7' ELSE '8–10' END price_band,count(*) n,count(*) FILTER(WHERE path_add_ts IS NOT NULL) adds,count(*) FILTER(WHERE view_buy_ts IS NOT NULL) buys FROM viewed WHERE price_bucket IS NOT NULL AND category_hash IS NOT NULL GROUP BY 1,2''')
c.execute('''CREATE OR REPLACE TABLE common_categories AS SELECT category_hash,sum(n) weight FROM price_categories GROUP BY 1 HAVING count(*)=3 AND min(n)>=100''')
table('price_standardized', '''SELECT price_band,sum(n) viewed_pairs,sum(adds) added_pairs,sum(buys) bought_pairs,sum(a.adds*1.0/a.n*c.weight)/sum(c.weight) standardized_add_rate,sum(a.buys*1.0/a.n*c.weight)/sum(c.weight) standardized_buy_rate,count(*) categories FROM price_categories a JOIN common_categories c USING(category_hash) GROUP BY 1 ORDER BY 1''')
table('price_bands', '''SELECT CASE WHEN price_bucket<=3 THEN '1–3' WHEN price_bucket<=7 THEN '4–7' ELSE '8–10' END price_band,count(*) n,count(*) FILTER(WHERE path_add_ts IS NOT NULL) adds,count(*) FILTER(WHERE view_buy_ts IS NOT NULL) buys FROM viewed WHERE price_bucket IS NOT NULL GROUP BY 1 ORDER BY 1''')
# Chronological split by session start prevents a session appearing in both
# ranking and evaluation. Boundary sessions crossing the split are excluded
# from the ranking period, so later events cannot leak into historical ranks.
start_day = pd.Timestamp(quality['start_ms'], unit='ms', tz='UTC').floor('D')
end_exclusive = pd.Timestamp(quality['end_ms'], unit='ms', tz='UTC').floor('D')+pd.Timedelta(days=1)
split = start_day + pd.Timedelta(days=(end_exclusive-start_day).days//2)
quality['popularity_split_utc'] = split.isoformat()
split_ms = int(split.timestamp()*1000)
quality['ranking_boundary_sessions_excluded'] = scalar(f'SELECT count(*) FROM sessions WHERE start_ts<{split_ms} AND end_ts>={split_ms}')
c.execute(f'''CREATE OR REPLACE TABLE ranks AS WITH counts AS (SELECT v.product_sku_hash,count(*) views FROM viewed v JOIN sessions s USING(session_id_hash) WHERE s.end_ts<{split_ms} GROUP BY 1), ranked AS (SELECT *,row_number() OVER(ORDER BY views DESC,product_sku_hash) r,count(*) OVER() n FROM counts) SELECT *,CASE WHEN r<=ceil(n*0.01) THEN 'Top 1%' WHEN r<=ceil(n*0.10) THEN 'Next 9%' WHEN r<=ceil(n*0.50) THEN 'Next 40%' ELSE 'Bottom 50%' END popularity FROM ranked''')
quality['ranking_skus'] = scalar('SELECT count(*) FROM ranks')
table('popularity', f'''SELECT coalesce(r.popularity,'Unseen in first half') popularity,count(*) viewed_pairs,count(distinct v.product_sku_hash) skus,count(*) FILTER(WHERE v.path_add_ts IS NOT NULL) added_pairs,count(*) FILTER(WHERE v.view_buy_ts IS NOT NULL) bought_pairs,avg(price_bucket) mean_price_bucket,count(*) FILTER(WHERE price_bucket>=8) high_price_pairs FROM viewed v LEFT JOIN ranks r USING(product_sku_hash) WHERE start_ts>={split_ms} GROUP BY 1''')
table('ranking_groups', 'SELECT popularity,count(*) skus,sum(views) viewed_pairs FROM ranks GROUP BY 1')
# Concentration uses SKU-level unique viewed session-product pairs, not raw
# repeated detail events. Purchase shares here refer to viewed-pair purchases.
table('concentration', '''WITH counts AS (SELECT product_sku_hash,count(*) views,count(*) FILTER(WHERE view_buy_ts IS NOT NULL) buys FROM viewed GROUP BY 1), ranked AS (SELECT *,row_number() OVER(ORDER BY views DESC,product_sku_hash) r,count(*) OVER() n FROM counts) SELECT count(*) skus,sum(views) viewed_pairs,sum(buys) bought_pairs,sum(views) FILTER(WHERE r<=ceil(n*0.1)) top10_views,sum(buys) FILTER(WHERE r<=ceil(n*0.1)) top10_buys FROM ranked''')
# Internal consistency checks catch denominator or join inflation.
f = pd.read_csv(OUT/'funnel.csv')
assert (f.viewed >= f.added).all() and (f.added >= f.bought).all()
assert scalar('SELECT count(*) FROM viewed') == int(f.loc[1,'viewed'])
assert scalar('SELECT sum(viewed_pairs) FROM (SELECT count(*) viewed_pairs FROM viewed GROUP BY price_bucket)') == int(f.loc[1,'viewed'])
assert scalar('SELECT count(*) FROM queries') == quality['search_rows']-quality['search_duplicates']
quality['observed_utc_start'] = pd.Timestamp(quality['start_ms'],unit='ms',tz='UTC').isoformat()
quality['observed_utc_end'] = pd.Timestamp(quality['end_ms'],unit='ms',tz='UTC').isoformat()
quality['observed_calendar_days'] = (end_exclusive-start_day).days
(OUT/'quality.json').write_text(json.dumps(quality,indent=2))
c.close()
working_dir.cleanup()
manifest = {
    'command': 'python analyze.py',
    'python': sys.version,
    'platform': platform.platform(),
    'packages': {'pandas': pd.__version__, 'numpy': np.__version__,
                 'duckdb': duckdb.__version__, 'matplotlib': matplotlib.__version__},
    'inputs': {p.name: {'bytes': p.stat().st_size,
              'sha256': hashlib.file_digest(p.open('rb'), 'sha256').hexdigest()}
              for p in sorted((ROOT/'data').iterdir()) if p.is_file()},
}
(OUT/'run_manifest.json').write_text(json.dumps(manifest,indent=2))
print(json.dumps(quality,indent=2), flush=True)
if (ROOT/'make_report.py').exists():
    import make_report
    make_report.build_report()
print('Analysis complete.', flush=True)
