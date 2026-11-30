"""Reproduce the EDA: python analysis.py (local CSV inputs only).

Requires pandas, numpy, duckdb, matplotlib. Outputs report.md, plots/*.png,
analysis_tables/*.csv and analysis_tables/quality.json. Input data is never changed.
Sessions are supplied IDs; purchase means a tracked purchase, not a verified order.
"""
from pathlib import Path
import ast, json
import duckdb
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'; OUT=ROOT/'analysis_tables'; PLOTS=ROOT/'plots'
OUT.mkdir(exist_ok=True); PLOTS.mkdir(exist_ok=True); (ROOT/'.eda_cache').mkdir(exist_ok=True)
c=duckdb.connect()
c.execute("SET threads=4"); c.execute("SET memory_limit='3GB'")
c.execute(f"SET temp_directory='{ROOT / '.eda_cache'}'")
def frame(sql): return c.execute(sql).fetchdf()
def table(name,sql):
 d=frame(sql); d.to_csv(OUT/f'{name}.csv',index=False); return d

def prepare():
 for name,file in [('braw','browsing_train'),('sraw','search_train'),('craw','sku_to_content')]:
  c.execute(f"CREATE TABLE {name} AS SELECT * FROM read_csv('{DATA/file}.csv', header=true, all_varchar=true)")
 c.execute('''CREATE TABLE b AS SELECT DISTINCT session_id_hash sid,event_type,product_action action,product_sku_hash sku,server_timestamp_epoch_ms::BIGINT ts,hashed_url FROM braw''')
 c.execute('''CREATE TABLE catalog AS SELECT product_sku_hash sku,category_hash category,try_cast(price_bucket AS INTEGER) price FROM craw''')
 q=frame('SELECT * FROM sraw')
 def parse(x):
  if x is None or pd.isna(x) or str(x).strip()=='': return None,'missing'
  try:
   a=ast.literal_eval(x)
   if isinstance(a,list) and all(isinstance(i,str) for i in a): return a,'valid'
  except (ValueError,SyntaxError): pass
  return None,'malformed'
 for col,short in [('product_skus_hash','results'),('clicked_skus_hash','clicks')]:
  parsed=q[col].map(parse); q[short]=parsed.map(lambda z:z[0]); q[short+'_status']=parsed.map(lambda z:z[1]); q['n_'+short]=q[short].map(lambda z:len(z) if z is not None else np.nan)
 q['any_click']=q.n_clicks.fillna(0)>0
 q['offlist_clicks']=[len(set(k or [])-set(r)) if r is not None else 0 for k,r in zip(q.clicks,q.results)]
 q['distinct_clicks']=q.clicks.map(lambda z:len(set(z or [])))
 q['duplicate_results']=q.results.map(lambda z:len(z)-len(set(z)) if z is not None else 0)
 q['result_group']=np.select([q.results_status.eq('missing'),q.results_status.eq('malformed'),q.n_results.eq(0)],['Missing list','Malformed list','Explicitly empty'],default='Nonempty list')
 q['ts']=q.server_timestamp_epoch_ms.astype('int64'); q['sid']=q.session_id_hash
 search=q[['sid','ts','any_click','n_results','n_clicks','results_status','clicks_status','result_group','offlist_clicks','distinct_clicks','duplicate_results']]
 c.register('search_df',search); c.execute('CREATE TABLE search AS SELECT * FROM search_df')
 c.execute('''CREATE TABLE pair0 AS SELECT sid,sku,min(ts) FILTER(WHERE action='detail') d,min(ts) FILTER(WHERE action='add') a,min(ts) FILTER(WHERE action='purchase') p,count(*) FILTER(WHERE action='remove') removals FROM b WHERE sku IS NOT NULL GROUP BY 1,2''')
 c.execute('''CREATE TABLE pair1 AS SELECT p.*,min(b.ts) FILTER(WHERE b.action='add' AND b.ts>=p.d) ad,min(b.ts) FILTER(WHERE b.action='add' AND b.ts>p.d) ad_strict,min(b.ts) FILTER(WHERE b.action='purchase' AND b.ts>=p.a) pa,min(b.ts) FILTER(WHERE b.action='purchase' AND b.ts>=p.d) pd FROM pair0 p JOIN b USING(sid,sku) GROUP BY ALL''')
 c.execute('''CREATE TABLE pairs AS SELECT p.*,min(b.ts) FILTER(WHERE b.action='purchase' AND b.ts>=p.ad) pad,min(b.ts) FILTER(WHERE b.action='purchase' AND b.ts>p.ad_strict) pad_strict FROM pair1 p JOIN b USING(sid,sku) GROUP BY ALL''')
 c.execute('''CREATE TABLE sessions0 AS SELECT sid,min(ts) start_ts,max(ts) end_ts,count(*) events,count(*) FILTER(WHERE action='detail') detail_events,count(distinct sku) FILTER(WHERE action='detail') detail_skus,min(ts) FILTER(WHERE action='detail') first_detail,min(ts) FILTER(WHERE action='add') first_add,min(ts) FILTER(WHERE action='purchase') first_purchase,max(ts) FILTER(WHERE action='purchase') last_purchase FROM b GROUP BY 1''')
 c.execute('''CREATE TABLE sessions AS SELECT s.*,coalesce(p.ordered_add,false) ordered_add,coalesce(p.ordered_purchase,false) ordered_purchase,coalesce(p.strict_purchase,false) strict_purchase,coalesce(p.add_purchase,false) add_purchase,coalesce(p.detail_purchase,false) detail_purchase,coalesce(p.has_remove,false) has_remove,coalesce(q.queries,0) queries,coalesce(q.clicked_queries,0) clicked_queries,q.first_search,q.last_search FROM sessions0 s LEFT JOIN (SELECT sid,bool_or(ad IS NOT NULL) ordered_add,bool_or(pad IS NOT NULL) ordered_purchase,bool_or(pad_strict IS NOT NULL) strict_purchase,bool_or(pa IS NOT NULL) add_purchase,bool_or(pd IS NOT NULL) detail_purchase,bool_or(removals>0) has_remove FROM pairs GROUP BY 1) p USING(sid) LEFT JOIN (SELECT sid,count(*) queries,count(*) FILTER(WHERE any_click) clicked_queries,min(ts) first_search,max(ts) last_search FROM search GROUP BY 1) q USING(sid)''')
 return q

def compute(q):
 quality={}
 def scalar(sql): return c.execute(sql).fetchone()[0]
 quality['raw_browsing_rows']=scalar('SELECT count(*) FROM braw'); quality['dedup_browsing_rows']=scalar('SELECT count(*) FROM b')
 quality['duplicate_browsing_rows']=quality['raw_browsing_rows']-quality['dedup_browsing_rows']
 quality['raw_search_rows']=len(q);quality['duplicate_search_rows']=scalar('SELECT count(*)-(SELECT count(*) FROM (SELECT DISTINCT * FROM sraw)) FROM sraw')
 quality['catalog_rows']=scalar('SELECT count(*) FROM catalog');quality['catalog_unique_skus']=scalar('SELECT count(distinct sku) FROM catalog');quality['catalog_missing_price']=scalar('SELECT count(*) FROM catalog WHERE price IS NULL')
 quality['missing_session_or_bad_time_browsing']=scalar('SELECT count(*) FROM braw WHERE session_id_hash IS NULL OR try_cast(server_timestamp_epoch_ms AS BIGINT) IS NULL')
 quality['missing_session_or_bad_time_search']=scalar('SELECT count(*) FROM sraw WHERE session_id_hash IS NULL OR try_cast(server_timestamp_epoch_ms AS BIGINT) IS NULL')
 quality['start']=str(pd.to_datetime(scalar('SELECT min(ts) FROM b'),unit='ms',utc=True));quality['end']=str(pd.to_datetime(scalar('SELECT max(ts) FROM b'),unit='ms',utc=True))
 quality['search_sessions']=scalar('SELECT count(distinct sid) FROM search');quality['matched_search_sessions']=scalar('SELECT count(*) FROM sessions WHERE queries>0')
 quality['malformed_results']=int(q.results_status.eq('malformed').sum());quality['malformed_clicks']=int(q.clicks_status.eq('malformed').sum());quality['blank_click_lists']=int(q.clicks_status.eq('missing').sum())
 quality['offlist_queries']=int((q.offlist_clicks>0).sum());quality['offlist_clicks']=int(q.offlist_clicks.sum());quality['known_result_clicks']=int(q.loc[q.results_status.eq('valid'),'distinct_clicks'].sum());quality['duplicate_result_entries']=int(q.duplicate_results.sum())
 quality['gaps_over_30m']=scalar('WITH x AS (SELECT sid,ts-lag(ts) OVER(PARTITION BY sid ORDER BY ts) gap FROM b) SELECT count(*) FROM x WHERE gap>1800000')
 quality['sessions_with_gap_over_30m']=scalar('WITH x AS (SELECT sid,ts-lag(ts) OVER(PARTITION BY sid ORDER BY ts) gap FROM b) SELECT count(distinct sid) FROM x WHERE gap>1800000')
 quality['remove_pairs']=scalar('SELECT count(*) FROM pairs WHERE removals>0')
 quality['remove_pairs_with_add']=scalar('SELECT count(*) FROM pairs WHERE removals>0 AND a IS NOT NULL')
 quality['remove_events_after_add']=scalar("SELECT count(*) FROM b JOIN pairs USING(sid,sku) WHERE action='remove' AND ts>=a")
 quality['search_outside_browse_window']=scalar('SELECT count(*) FROM sessions WHERE queries>0 AND (first_search<start_ts OR last_search>end_ts)')
 table('action_quality', '''SELECT action,count(*) events,count(distinct b.sid) sessions,count(distinct b.sku) skus,count(*) FILTER(WHERE b.sku IS NOT NULL AND cat.sku IS NULL) unmatched_sku,count(*) FILTER(WHERE b.sku IS NOT NULL AND cat.price IS NULL) missing_price FROM b LEFT JOIN catalog cat USING(sku) GROUP BY 1 ORDER BY events DESC''')
 funnel=table('funnel', '''SELECT count(*) sessions,count(*) FILTER(WHERE first_detail IS NOT NULL) detail_sessions,count(*) FILTER(WHERE first_add IS NOT NULL) any_add_sessions,count(*) FILTER(WHERE first_purchase IS NOT NULL) any_purchase_sessions,count(*) FILTER(WHERE ordered_add) ordered_add_sessions,count(*) FILTER(WHERE ordered_purchase) ordered_purchase_sessions,count(*) FILTER(WHERE strict_purchase) strict_purchase_sessions,count(*) FILTER(WHERE add_purchase) add_purchase_sessions,count(*) FILTER(WHERE detail_purchase) detail_purchase_sessions,count(*) FILTER(WHERE has_remove) remove_sessions FROM sessions''')
 completeness=table('purchase_completeness', '''SELECT CASE WHEN ordered_purchase THEN 'View → add → purchase' WHEN add_purchase THEN 'Add → purchase; no full chain' WHEN detail_purchase THEN 'View → purchase; no linked add' ELSE 'No prior linked view or add' END path,count(*) sessions FROM sessions WHERE first_purchase IS NOT NULL GROUP BY 1 ORDER BY sessions DESC''')
 monthly=table('monthly', '''SELECT strftime(to_timestamp(start_ts/1000.0),'%Y-%m') period,count(*) sessions,count(*) FILTER(WHERE first_detail IS NOT NULL) detail_sessions,count(*) FILTER(WHERE ordered_add) ordered_add_sessions,count(*) FILTER(WHERE ordered_purchase) ordered_purchase_sessions,count(*) FILTER(WHERE first_purchase IS NOT NULL) purchase_sessions,count(*) FILTER(WHERE queries>0) search_sessions FROM sessions GROUP BY 1 ORDER BY 1''')
 daily=table('daily', '''SELECT cast(to_timestamp(ts/1000.0) AS DATE) event_date,count(*) events,count(distinct sid) sessions,count(distinct sid) FILTER(WHERE action='purchase') purchase_sessions FROM b GROUP BY 1 ORDER BY 1''')
 search_lists=table('search_lists','SELECT result_group,count(*) queries,count(*) FILTER(WHERE any_click) clicked_queries,sum(n_results) result_entries,sum(n_clicks) click_entries FROM search GROUP BY 1 ORDER BY queries DESC')
 search_groups=table('search_groups', '''SELECT CASE WHEN queries=0 THEN 'No recorded search' WHEN clicked_queries=0 THEN 'Search, no recorded click' ELSE 'Search with recorded click' END search_group,count(*) sessions,count(*) FILTER(WHERE first_purchase IS NOT NULL) buyers,count(*) FILTER(WHERE first_add IS NOT NULL) adders,count(*) FILTER(WHERE first_purchase>first_search) first_purchase_after_search,count(*) FILTER(WHERE first_purchase<=first_search) first_purchase_before_or_at_search,count(*) FILTER(WHERE last_purchase>first_search) any_purchase_after_search,count(*) FILTER(WHERE first_detail IS NOT NULL) detail_sessions,count(*) FILTER(WHERE first_detail IS NOT NULL AND first_purchase IS NOT NULL) buyers_with_detail,median(detail_skus) median_detail_skus,median((end_ts-start_ts)/60000.0) median_minutes FROM sessions GROUP BY 1 ORDER BY sessions DESC''')
 search_month=table('search_month', '''SELECT strftime(to_timestamp(start_ts/1000.0),'%Y-%m') period,queries>0 used_search,count(*) sessions,count(*) FILTER(WHERE first_purchase IS NOT NULL) buyers FROM sessions GROUP BY 1,2 ORDER BY 1,2''')
 search_intensity=table('search_intensity', '''SELECT CASE WHEN n=1 THEN '1 query' WHEN n=2 THEN '2 queries' ELSE '3+ queries' END intensity,count(*) sessions,sum(n) queries FROM (SELECT sid,count(*) n FROM search GROUP BY 1) GROUP BY 1''')
 pair_price=table('price_conversion', '''SELECT coalesce(cat.price,0) price,count(*) views,count(*) FILTER(WHERE ad IS NOT NULL) adds,count(*) FILTER(WHERE pad IS NOT NULL) funnel_buys,count(*) FILTER(WHERE pd IS NOT NULL) buys,count(distinct p.sku) skus FROM pairs p JOIN catalog cat USING(sku) WHERE d IS NOT NULL GROUP BY 1 ORDER BY 1''')
 category_price=table('category_price', '''SELECT split_part(category,'/',1) category,price,count(*) views,count(*) FILTER(WHERE ad IS NOT NULL) adds,count(*) FILTER(WHERE pd IS NOT NULL) buys FROM pairs JOIN catalog USING(sku) WHERE d IS NOT NULL AND price IS NOT NULL GROUP BY 1,2''')
 pair_quality=table('pair_quality', '''SELECT count(*) purchase_pairs,count(*) FILTER(WHERE d IS NOT NULL) with_any_detail,count(*) FILTER(WHERE pd IS NOT NULL) with_prior_detail,count(*) FILTER(WHERE pa IS NOT NULL) with_prior_add,count(*) FILTER(WHERE pad IS NOT NULL) full_chain,count(*) FILTER(WHERE cat.price IS NULL) missing_price,count(*) FILTER(WHERE cat.price IS NULL AND pd IS NOT NULL) missing_price_with_prior_detail FROM pairs JOIN catalog cat USING(sku) WHERE p IS NOT NULL''')
 # Popularity fixed in the first 30 calendar dates, outcomes in subsequent dates.
 start=pd.Timestamp(quality['start']).normalize(); cutoff=int((start+pd.Timedelta(days=30)).timestamp()*1000)
 quality['popularity_cutoff']=str(pd.to_datetime(cutoff,unit='ms',utc=True))
 c.execute(f'''CREATE TABLE sku_pop AS SELECT sku,count(*) FILTER(WHERE d<{cutoff}) early_view_sessions,count(*) FILTER(WHERE d>={cutoff}) later_view_sessions,count(*) FILTER(WHERE d>={cutoff} AND ad IS NOT NULL) later_adds,count(*) FILTER(WHERE d>={cutoff} AND pd IS NOT NULL) later_buys FROM pairs WHERE d IS NOT NULL GROUP BY 1''')
 sp=frame('SELECT * FROM sku_pop'); early=sp.loc[sp.early_view_sessions>0,'early_view_sessions']; median=float(early.quantile(.5)); p90=float(early.quantile(.9))
 quality['popularity_median']=median;quality['popularity_p90']=p90
 sp['pop_group']=np.select([sp.early_view_sessions.eq(0),sp.early_view_sessions<=median,sp.early_view_sessions<=p90],['No early views',f'Low (1–{median:g})',f'Middle (>{median:g}–{p90:g})'],default=f'High (>{p90:g})')
 c.register('pop_df',sp); c.execute('CREATE TABLE popularity_sku AS SELECT * FROM pop_df')
 popularity=table('popularity', '''SELECT pop_group,count(*) skus,count(*) FILTER(WHERE later_view_sessions>0) later_viewed_skus,sum(early_view_sessions) early_views,sum(later_view_sessions) views,sum(later_adds) adds,sum(later_buys) buys FROM popularity_sku GROUP BY 1 ORDER BY early_views''')
 pop_price=table('popularity_price', f"""SELECT ps.pop_group,cat.price,count(*) views,count(*) FILTER(WHERE p.ad IS NOT NULL) adds,count(*) FILTER(WHERE p.pd IS NOT NULL) buys FROM pairs p JOIN popularity_sku ps USING(sku) JOIN catalog cat USING(sku) WHERE p.d>={cutoff} AND cat.price IS NOT NULL GROUP BY 1,2 ORDER BY 1,2""")
 # Overall catalog demand concentration, measured on distinct session-product views.
 allsku=table('sku_conversion', '''SELECT sku,count(*) views,count(*) FILTER(WHERE ad IS NOT NULL) adds,count(*) FILTER(WHERE pd IS NOT NULL) buys FROM pairs WHERE d IS NOT NULL GROUP BY 1 ORDER BY views DESC,sku''')
 topn=int(np.ceil(len(allsku)*.1)); quality['top_decile_skus']=topn;quality['viewed_skus']=len(allsku);quality['top_decile_view_share']=float(allsku.head(topn).views.sum()/allsku.views.sum());quality['top_decile_buy_share']=float(allsku.head(topn).buys.sum()/allsku.buys.sum())
 quality['queries_per_search_session']=len(q)/quality['search_sessions']
 quality['query_count_quantiles']=q.groupby('sid').size().quantile([.5,.9,.99,1]).to_dict()
 quality['result_count_quantiles']=q.loc[q.n_results>0,'n_results'].quantile([.5,.9,.99,1]).to_dict()
 (OUT/'quality.json').write_text(json.dumps(quality,indent=2))
 for name in ['funnel','purchase_completeness','monthly','search_lists','search_groups','search_intensity','price_conversion','pair_quality','popularity']:
  print('\n'+name+'\n'+pd.read_csv(OUT/f'{name}.csv').to_string(index=False),flush=True)
 print('\nQUALITY\n'+json.dumps(quality,indent=2),flush=True)
 return quality

def validate_outputs():
 """Check cohort accounting and bounds before rendering business conclusions."""
 def read(name): return pd.read_csv(OUT/f'{name}.csv')
 f=read('funnel').iloc[0]
 assert f.sessions >= f.detail_sessions >= f.ordered_add_sessions >= f.ordered_purchase_sessions
 assert f.any_purchase_sessions >= f.ordered_purchase_sessions
 assert read('purchase_completeness').sessions.sum() == f.any_purchase_sessions
 assert read('search_groups').sessions.sum() == f.sessions
 assert read('search_groups').buyers.sum() == f.any_purchase_sessions
 assert read('search_lists').queries.sum() == c.execute('SELECT count(*) FROM search').fetchone()[0]
 for name in ['price_conversion','popularity','popularity_price']:
  d=read(name)
  assert (d.views >= d.adds).all() and (d.views >= d.buys).all()
 assert read('price_conversion').views.sum() == c.execute('SELECT count(*) FROM pairs WHERE d IS NOT NULL').fetchone()[0]
 assert c.execute('SELECT count(*) FROM catalog').fetchone()[0] == c.execute('SELECT count(distinct sku) FROM catalog').fetchone()[0]
 assert c.execute("SELECT count(*) FROM catalog WHERE price IS NOT NULL AND price NOT BETWEEN 1 AND 10").fetchone()[0] == 0
 assert c.execute("SELECT count(*) FROM search WHERE results_status='malformed' OR clicks_status='malformed'").fetchone()[0] == 0
 print('Cohort accounting and rate-bound checks passed.', flush=True)

if __name__=='__main__':
 q=prepare()
 quality=compute(q)
 validate_outputs()
 from render_report import render
 render(ROOT)

